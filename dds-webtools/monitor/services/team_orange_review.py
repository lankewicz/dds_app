"""Conferência manual de observações do coletor; nunca altera a fonte bruta."""
from __future__ import annotations

import hashlib
import json
import os
import re
import uuid
from datetime import datetime, date, timedelta
from zoneinfo import ZoneInfo
from typing import Any

from google.cloud import firestore
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from services.firestore_client import db
from services.teams_service import clear_teams_cache, get_team, _read_equipment_map
from services.team_assignment_history import (SUBCOLLECTION, build_month_record,
    latest_month, month_values, validate_month, validate_effective_date, record_version)

FIELDS = {
    'contract': 'Contrato', 'agency': 'Agência', 'city': 'Base / cidade',
    'workSchedule': 'Turno previsto', 'tablet': 'Tablet', 'tabletPhone': 'Nº Tablet',
    'electricians': 'Eletricistas', 'vehicleCode': 'Veículo observado',
    'licensePlate': 'Placa', 'tracker': 'Rastreador', 'vehicleBlock': 'Bloqueio', 'insurance': 'Seguro',
}


class ReviewConflict(ValueError):
    pass


def clean(value: Any) -> str:
    if not isinstance(value, (str, int, float)) or isinstance(value, bool):
        return ''
    text = str(value).strip()
    if text.upper() in ('NÃO IDENTIFICADO', 'NAO IDENTIFICADO', 'NÃO INFORMADO', 'NAO INFORMADO', '-', 'N/A'):
        return ''
    return text


def schedule_text(value: Any) -> str:
    if not isinstance(value, dict):
        return clean(value)
    if isinstance(value.get('days'), list):
        names = ['Seg', 'Ter', 'Qua', 'Qui', 'Sex', 'Sáb', 'Dom']
        groups = {}
        for day in value['days']:
            if not isinstance(day, dict) or day.get('dayOfWeek') not in range(1, 8):
                continue
            hours = 'folga' if day.get('isRestDay') else ' / '.join(
                '–'.join(clean(day.get(k)) for k in pair if clean(day.get(k)))
                for pair in [('entry1', 'exit1'), ('entry2', 'exit2')]
                if any(clean(day.get(k)) for k in pair))
            if hours:
                groups.setdefault(hours, []).append(names[day['dayOfWeek'] - 1])
        return ' · '.join('/'.join(days) + ': ' + hours for hours, days in groups.items())
    start = next((clean(value.get(k)) for k in ('start', 'inicio', 'horaEntrada', 'entrada') if clean(value.get(k))), '')
    end = next((clean(value.get(k)) for k in ('end', 'fim', 'horaSaida', 'saida') if clean(value.get(k))), '')
    return ' às '.join(v for v in (start, end) if v)


def people(value: Any) -> list[dict]:
    if not isinstance(value, list):
        return []
    result = []
    for person in value:
        if not isinstance(person, dict):
            continue
        name = clean(person.get('fullName') or person.get('nome'))
        if name:
            item = {'fullName': name, 'registration': clean(person.get('registration') or person.get('registro'))}
            if item not in result:
                result.append(item)
    return result


def current_values(team: dict) -> dict:
    equipment = team.get('equipment') or {}
    tablet = equipment.get('tablet') or {}
    result = {key: clean(team.get(key)) for key in FIELDS}
    result['city'] = result['city'] or clean(team.get('cityBase') or team.get('cidadeBase'))
    result['licensePlate'] = result['licensePlate'] or clean(team.get('plate'))
    for key in ('teamType', 'displayName', 'base'):
        result[key] = clean(team.get(key))
    result['workSchedule'] = clean(team.get('workScheduleNote')) or schedule_text(team.get('workSchedule'))
    result['tablet'] = clean(tablet.get('identifier'))
    result['tabletPhone'] = clean(tablet.get('phoneNumber'))
    members = team.get('members') or []
    if isinstance(members, str):
        members = members.split(',')
    result['electricians'] = people(team.get('electricians')) or [
        {'fullName': clean(name), 'registration': ''} for name in members if isinstance(name, str) and clean(name)]
    return result


def _stamp(value: Any) -> float:
    try:
        return datetime.fromisoformat(str(value).replace('Z', '+00:00')).timestamp()
    except (TypeError, ValueError):
        return 0


def summary_shift(row: dict, day: str) -> dict:
    """A referência do turno é evidência operacional; collectedAt só data a publicação."""
    reference = clean(row.get('turnoReferencia'))
    result = {'operationalDate': day, 'shiftReference': reference}
    parts = reference.split('|', 1)
    if len(parts) == 2:
        match = re.search(r'(?:(\(\d{2}/\d{2}\))\s*)?(\d{2}:\d{2})', parts[1])
        if match:
            try:
                base = date.fromisoformat(day)
                reference_date = re.search(r'\d{2}/\d{2}/\d{4}', parts[0])
                if reference_date:
                    base = datetime.strptime(reference_date.group(), '%d/%m/%Y').date()
                if match.group(1):
                    month_day = datetime.strptime(match.group(1), '(%d/%m)')
                    base = date(base.year, month_day.month, month_day.day)
                    if base > date.fromisoformat(day):
                        base = base.replace(year=base.year - 1)
                result['observedAt'] = datetime.combine(base, datetime.strptime(match.group(2), '%H:%M').time(),
                                                        ZoneInfo(os.getenv('DDS_TIMEZONE', 'America/Sao_Paulo'))).isoformat()
            except ValueError:
                pass
    return result


def merge_daily_summary(observation: dict, snapshot: dict, registry: dict, payload: dict, reference: str) -> dict:
    """Acrescenta atribuições da listagem diária já publicada pelo coletor."""
    day = clean(payload.get('data'))
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', day):
        return observation
    company = clean(payload.get('empresa') or payload.get('empresaKey'))
    if company and company.casefold() != os.getenv('ROTALOG_EMPRESA', 'ChicoEletro').casefold():
        raise ValueError('Resumo diário pertence a outra empresa.')
    rows = (payload.get('resumoEquipes') or {}).get('registros') or []
    key = clean(snapshot.get('teamKey')).upper()
    rows = [row for row in rows if isinstance(row, dict) and clean(row.get('equipe')).upper() == key]
    permanent = (registry.get('teams') or {}).get(observation['teamId']) or {}
    assignments = permanent.get('vehicleAssignments') or []
    candidates = []
    for row in rows:
        provenance = {**summary_shift(row, day), 'reference': reference, 'collectedAt': payload.get('collectedAt')}
        # Um veículo pode mudar de equipe. O dia consultado precisa pertencer à identidade vinculada.
        if assignments:
            def belongs(assignment):
                if clean(assignment.get('vehicleCode')).upper() != key:
                    return False
                stamp = provenance.get('observedAt')
                if stamp:
                    at = _stamp(stamp)
                    return (not assignment.get('from') or _stamp(assignment['from']) <= at) and (not assignment.get('to') or at < _stamp(assignment['to']))
                return (not assignment.get('from') or clean(assignment['from'])[:10] <= day) and (not assignment.get('to') or day < clean(assignment['to'])[:10])
            if not any(belongs(assignment) for assignment in assignments):
                continue
        values = {'agency': clean(row.get('agencia')), 'contract': clean(row.get('contrato')),
                  'city': clean(row.get('cidadeBase') or row.get('cidade')),
                  'licensePlate': clean(row.get('placa')), 'vehicleCode': clean(row.get('equipe')),
                  'tablet': clean(row.get('tablet')).replace('*', '').strip(),
                  'electricians': people([{'fullName': row.get(f'eletricista{i}Nome'),
                                           'registration': row.get(f'eletricista{i}Registro')} for i in (1, 2)])}
        candidates.append((provenance, values))
    for field in ('agency', 'contract', 'city', 'licensePlate', 'vehicleCode', 'tablet', 'electricians'):
        populated = [(meta, values[field]) for meta, values in candidates if values[field]]
        if field == 'electricians':
            populated = [(meta, value) for meta, value in populated if len(value) == 2 and all(p['registration'] for p in value)]
        if not populated:
            continue
        latest = max(_stamp(meta.get('observedAt')) for meta, _ in populated)
        newest = [(meta, value) for meta, value in populated if _stamp(meta.get('observedAt')) == latest]
        signatures = {json.dumps(value, sort_keys=True, ensure_ascii=True) for _, value in newest}
        if len(signatures) != 1:
            observation.setdefault('warnings', []).append('Resumo diário com valores divergentes para ' + FIELDS[field] + '; confira a origem.')
            observation.setdefault('conflicts', []).append({'field': field, 'operationalDate': day,
                                                           'observedAt': newest[0][0].get('observedAt')})
            continue
        meta, value = newest[0]
        old_meta = observation['provenance'].get(field) or {}
        old_day = clean(old_meta.get('operationalDate'))
        if observation['values'][field] and (old_day > day or (old_day == day and _stamp(old_meta.get('observedAt')) > latest)):
            continue
        observation['values'][field] = value
        observation['available'][field] = True
        observation['provenance'][field] = meta
    return observation


def load_summary(snapshot: dict, registry: dict, store, root: str, warnings: list) -> tuple[dict, str]:
    """Último resumo disponível em até sete dias, com a data real do arquivo."""
    today = datetime.now(ZoneInfo(os.getenv('DDS_TIMEZONE', 'America/Sao_Paulo'))).date()
    start = max(today, date.fromisoformat(snapshot['operationalDate']))
    prefix = root.rsplit('/', 1)[0] + '/quilometragem/diario/'
    for offset in range(7):
        day = (start - timedelta(days=offset)).isoformat()
        path = prefix + day + '.json.gz'
        try:
            payload = store.load_blob(path)
        except Exception:
            warnings.append('Resumo diário indisponível: ' + path)
            return {}, path
        rows = (payload.get('resumoEquipes') or {}).get('registros') or []
        if any(isinstance(row, dict) and clean(row.get('equipe')).upper() == clean(snapshot.get('teamKey')).upper() for row in rows):
            return payload, path
    return {}, ''


def build_observation(snapshot: dict, registry: dict, personnel: dict, *, source: str, references: dict) -> dict:
    """Mapeia somente evidência explícita, sem usar assignmentChanges como aprovação."""
    team_id = clean(snapshot.get('teamId'))
    permanent = (registry.get('teams') or {}).get(team_id) or {}
    assignments = [a for a in permanent.get('assignmentHistory', []) if isinstance(a, dict) and _stamp(a.get('observedAt'))]
    assignment = max(assignments, key=lambda a: _stamp(a.get('observedAt')), default={})
    connection = snapshot.get('conexao') or {}
    shift = (snapshot.get('jornada') or {}).get('turno') or {}
    values = {key: '' for key in FIELDS}
    values['electricians'] = []
    provenance = {}
    observed_at = snapshot.get('updatedAt') or snapshot.get('updatedAtIso')
    day = clean(snapshot.get('operationalDate'))
    for key in ('contract', 'city', 'licensePlate', 'tracker', 'vehicleBlock', 'insurance'):
        values[key] = clean(snapshot.get(key))
    values['agency'] = clean(snapshot.get('agency') or snapshot.get('base'))
    values['tablet'] = clean(connection.get('identificadorEquipamento') or snapshot.get('identificadorEquipamento'))
    values['workSchedule'] = schedule_text(snapshot.get('workSchedule'))
    vehicle = clean(shift.get('vehicleCodeAtShiftOpen') or connection.get('veiculo'))
    if re.fullmatch(r'E[A-Z0-9]{3,7}', vehicle):
        values['vehicleCode'] = vehicle
    # Uma atribuição histórica tem sua própria data e procedência, nunca a hora do índice atual.
    if assignment:
        for key, raw in [('agency', assignment.get('base')), ('tablet', assignment.get('tablet')),
                         ('vehicleCode', assignment.get('vehicleCode')), ('electricians', assignment.get('electricians'))]:
            value = people(raw) if key == 'electricians' else clean(raw)
            if key != 'electricians' and values[key] and _stamp(assignment.get('observedAt')) < _stamp(observed_at):
                continue
            if value:
                values[key] = value
                provenance[key] = {'reference': references['registry'], 'observedAt': assignment.get('observedAt'),
                                   'operationalDate': assignment.get('operationalDate')}
    # Compatibilidade com o cadastro publicado antes de assignmentHistory.
    if not values['electricians']:
        crews = [c for c in permanent.get('crewHistory', []) if isinstance(c, dict) and _stamp(c.get('observedAt'))]
        crew = max(crews, key=lambda c: _stamp(c.get('observedAt')), default={})
        professionals = {p.get('professionalId'): p for p in permanent.get('professionals', []) if isinstance(p, dict)}
        crew_people = people([professionals.get(pid, {}) for pid in crew.get('professionalIds', [])])
        if crew_people:
            values['electricians'] = crew_people
            provenance['electricians'] = {'reference': references['registry'], 'observedAt': crew.get('observedAt'),
                                          'operationalDate': clean(crew.get('observedAt'))[:10]}
    # O índice diário pode unir várias formações. Mais de dois nomes exige revisão da origem.
    for entry in personnel.get('registros', []):
        if clean(entry.get('equipe')).upper() != clean(snapshot.get('teamKey')).upper():
            continue
        if not values['tablet'] and clean(entry.get('tablet')):
            values['tablet'] = clean(entry.get('tablet'))
            provenance['tablet'] = {'reference': references['personnel'], 'operationalDate': personnel.get('data')}
        daily_people = people(entry.get('eletricistas'))
        crew_day = (provenance.get('electricians') or {}).get('operationalDate') or ''
        if len(daily_people) == 2 and clean(personnel.get('data')) > crew_day:
            values['electricians'] = daily_people
            provenance['electricians'] = {'reference': references['personnel'], 'operationalDate': personnel.get('data')}
    for key in FIELDS:
        provenance.setdefault(key, {'reference': references['index'], 'observedAt': observed_at, 'operationalDate': day})
    available = {key: bool(value) for key, value in values.items()}
    # Formação parcial não confirma remoção de integrante.
    available['electricians'] = len(values['electricians']) == 2 and all(p['registration'] for p in values['electricians'])
    return {'teamId': team_id, 'source': source, 'observedAt': observed_at, 'operationalDate': day,
            'values': values, 'available': available, 'provenance': provenance,
            'shift': {'status': clean(shift.get('status')), 'inicio': clean(shift.get('inicio')), 'fim': clean(shift.get('fim'))}}


def load_observation(team_key: str, accepted_id: str = '') -> dict:
    from bdo.services.rotalog_change_tracker import RotalogGcsSnapshotStore
    from bdo.services.rotalog_monitor_source import load_monitor_index
    bucket = os.getenv('DDS_BUCKET_NAME', 'dds-treinamentos.firebasestorage.app')
    root = os.getenv('ROTALOG_TEAM_STORAGE_PREFIX', 'dados/chicoeletro/rotalog/equipes').rstrip('/')
    index_path = os.getenv('ROTALOG_GCS_CACHE_BLOB', root + '/current/index.json.gz')
    store = RotalogGcsSnapshotStore(bucket, index_path)
    index, source = load_monitor_index(store.load)
    company = clean(index.get('company') or index.get('empresa'))
    expected = os.getenv('ROTALOG_EMPRESA', 'ChicoEletro')
    if company and company.casefold() != expected.casefold():
        raise ValueError('A fonte publicada pertence a outra empresa. O cadastro foi preservado.')
    snapshots = index.get('equipes', index.get('snapshots', {}))
    if accepted_id:
        matches = [s for s in snapshots.values() if s.get('teamId') == accepted_id]
        if len(matches) != 1:
            raise ValueError('A identidade vinculada não tem observação única. Confira o vínculo da equipe.')
        snapshot = dict(matches[0])
    else:
        snapshot = dict(snapshots.get(team_key.upper()) or {})
    if not snapshot:
        raise ValueError('Equipe sem observação publicada pelo Orange Pi. O cadastro foi preservado.')
    snapshot.setdefault('teamKey', team_key)
    if not clean(snapshot.get('teamId')):
        raise ValueError('Observação sem identidade estável da equipe. Confira o vínculo antes de atualizar.')
    day = clean(snapshot.get('operationalDate'))
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', day):
        raise ValueError('Observação sem data operacional válida.')
    refs = {'index': index_path, 'registry': root + '/team-registry.json.gz',
            'personnel': root.rsplit('/', 1)[0] + '/eletricistas/diario/' + day + '.json.gz'}
    warnings = []
    def optional(path):
        try:
            return store.load_blob(path)
        except Exception:
            warnings.append('Fonte complementar indisponível: ' + path)
            return {}
    registry = optional(refs['registry'])
    result = build_observation(snapshot, registry, optional(refs['personnel']),
                               source=source, references=refs)
    result['warnings'] = warnings
    summary, summary_reference = load_summary(snapshot, registry, store, root, warnings)
    result = merge_daily_summary(result, snapshot, registry, summary, summary_reference)
    return result


def _signer():
    secret = os.getenv('APP_SECRET_KEY', '').strip()
    if not secret:
        raise RuntimeError('Assinatura da revisão indisponível.')
    return URLSafeTimedSerializer(secret, salt='team-orange-review-v1')


def create_review(team_key: str, empresa: str, month: str | None = None, import_context: str | None = None) -> dict:
    context = None
    if import_context:
        from services.team_import_context import read_context
        context = read_context(import_context, team_key, month)
        month = context['monthKey']
    elif month:
        raise ValueError('Selecione o arquivo de produção para identificar a competência da conferência.')
    expected = os.getenv('ROTALOG_EMPRESA', 'ChicoEletro')
    if empresa.casefold() != expected.casefold():
        raise ValueError('Empresa sem fonte ROTALOG configurada para comparação.')
    team = get_team(team_key)
    if not team and not context:
        raise ValueError('Equipe não encontrada no cadastro.')
    if not team and not re.fullmatch(r'[A-Z0-9][A-Z0-9_-]{1,39}', team_key.upper()):
        raise ValueError('Código da equipe inválido para cadastro.')
    ref = db.collection('dds_teams').document(team['teamKey'] if team else team_key.upper())
    snap = ref.get()
    data = snap.to_dict() or {}
    if month:
        validate_month(month)
    try:
        if month:
            from services.team_month_observation import load_month_observation
            observation = load_month_observation(snap.id, month, clean(data.get('rotalogTeamId')))
        else:
            observation = load_observation(team['teamKey'], clean(data.get('rotalogTeamId')))
    except Exception:
        if not month:
            raise
        observation = {'teamId': clean(data.get('rotalogTeamId')), 'monthKey': month, 'values': {}, 'available': {},
                       'provenance': {}, 'warnings': ['Observação ROTALOG indisponível. Confira os dados manualmente.'], 'source': 'unavailable'}
    current = current_values({**data, 'equipment': _read_equipment_map(data)})
    signed = {'id': uuid.uuid4().hex, 'teamKey': snap.id, 'empresa': empresa,
              'version': snap.update_time.isoformat() if snap.exists else None, 'observation': observation}
    if context:
        signed['importContext'] = context
    record = None
    if month:
        record = latest_month(ref, month)
        current = month_values(record, month, current)
        signed.update(monthKey=month, current=current, monthVersion=record_version(record))
    token = _signer().dumps(signed)
    labels = {k: FIELDS[k] for k in ('city', 'contract', 'agency', 'electricians', 'vehicleCode', 'licensePlate', 'tracker', 'insurance', 'vehicleBlock')} if month else FIELDS
    return {'teamKey': snap.id, 'current': current, 'observation': observation,
            'labels': labels, 'reviewToken': token, 'monthKey': month,
            'assignment': record, 'newTeam': not snap.exists,
            'initialRegistryFallback': bool(month and not record), 'importContext': context}


def validate_changes(changes: dict) -> dict:
    if not changes or set(changes) - set(FIELDS):
        raise ValueError('Selecione os campos que deseja atualizar.')
    out = {}
    for key, value in changes.items():
        if key == 'electricians':
            parsed = people(value)
            if len(parsed) != 2 or not all(p['registration'] for p in parsed) or len({p['registration'] for p in parsed}) != 2:
                raise ValueError('Informe os dois eletricistas com nome e matrícula.')
            if any(len(p['fullName']) > 200 or len(p['registration']) > 40 for p in parsed):
                raise ValueError('Dados de eletricista excedem o tamanho permitido.')
            out[key] = parsed
        else:
            if not isinstance(value, str) or len(value) > (1000 if key == 'workSchedule' else 200) or not clean(value):
                raise ValueError('Valor inválido ou insuficiente para ' + FIELDS[key] + '.')
            if key == 'licensePlate':
                from services.team_vehicle_fields import normalize_plate
                out[key] = normalize_plate(value)
            else:
                out[key] = value.strip()
    return out


def save_review(token: str, changes: dict, actor: str, *, effective_from: str | None = None,
                note: str = '', decision: str = 'confirmed') -> dict:
    try:
        review = _signer().loads(token, max_age=1800)
    except (BadSignature, SignatureExpired) as exc:
        raise ReviewConflict('A revisão expirou ou é inválida. Clique em Atualizar novamente.') from exc
    if review.get('monthKey'):
        return _save_month_review(review, changes, actor, effective_from, note, decision)
    changes = validate_changes(changes)
    ref = db.collection('dds_teams').document(review['teamKey'])
    digest = hashlib.sha256(json.dumps(changes, sort_keys=True, ensure_ascii=True).encode()).hexdigest()
    audit_ref = ref.collection('assignment_decisions').document(review['id'])

    @firestore.transactional
    def commit(transaction):
        decision = audit_ref.get(transaction=transaction)
        if decision.exists:
            if (decision.to_dict() or {}).get('digest') != digest:
                raise ReviewConflict('Esta revisão já foi salva. Atualize antes de fazer outra alteração.')
            return {'ok': True, 'alreadySaved': True, 'teamKey': review['teamKey']}
        snap = ref.get(transaction=transaction)
        if not snap.exists or snap.update_time.isoformat() != review['version']:
            raise ReviewConflict('O cadastro mudou enquanto você revisava. Atualize a comparação antes de salvar.')
        before = snap.to_dict() or {}
        equipment = before.get('equipment') or {}
        tablet = dict(equipment.get('tablet') or {})
        patch = {}
        for key, value in changes.items():
            if key == 'electricians':
                patch['electricians'] = value
                patch['members'] = [p['fullName'] for p in value]
                names = {name.casefold() for name in patch['members']}
                if clean(before.get('motorista')).casefold() not in names:
                    patch['motorista'] = None
                patch['coringas'] = [name for name in before.get('coringas', []) if isinstance(name, str) and name.casefold() in names]
            elif key in ('tablet', 'tabletPhone'):
                tablet['identifier' if key == 'tablet' else 'phoneNumber'] = value
            elif key == 'workSchedule' and isinstance(before.get('workSchedule'), dict):
                patch['workScheduleNote'] = value
            else:
                patch[key] = value
        if 'tablet' in changes or 'tabletPhone' in changes:
            tablet['summary'] = tablet.get('identifier') or tablet.get('summary') or ''
            from datetime import timezone
            tablet['lastChangedAt'] = datetime.now(timezone.utc).isoformat()
            tablet['lastChangeReason'] = 'Conferência manual dos dados do Orange Pi'
            patch['equipment'] = {**equipment, 'tablet': tablet}
            patch['tablet'] = tablet['summary']
            transaction.set(ref.collection('equipment_history').document(review['id']), {
                'equipmentType': 'tablet', 'equipmentLabel': 'Tablet', 'teamKey': snap.id,
                'before': equipment.get('tablet') or {}, 'after': tablet, 'changedByName': actor,
                'changeReason': tablet['lastChangeReason'], 'changedAt': firestore.SERVER_TIMESTAMP,
                'changedByDeviceModel': 'DDS_TURNOS_MONITOR'})
        patch['rotalogTeamId'] = review['observation']['teamId']
        transaction.set(ref, patch, merge=True)
        transaction.set(audit_ref, {'decision': 'accepted', 'actorEmail': actor, 'empresa': review['empresa'],
                                  'before': {k: before.get(k) for k in patch}, 'after': patch,
                                  'observation': review['observation'], 'digest': digest,
                                  'decidedAt': firestore.SERVER_TIMESTAMP})
        return {'ok': True, 'teamKey': snap.id}
    result = commit(db.transaction())
    clear_teams_cache()
    return result


def _save_month_review(review, changes, actor, effective_from, note, decision):
    month = validate_month(review['monthKey'])
    if ((review.get('importContext') or {}).get('monthKey') != month
            or review['observation'].get('monthKey') != month):
        raise ReviewConflict('Atualize a conferência a partir do arquivo de produção antes de salvar.')
    effective_from = validate_effective_date(month, effective_from)
    today = datetime.now(ZoneInfo(os.getenv('DDS_TIMEZONE', 'America/Sao_Paulo'))).date().isoformat()
    if effective_from > today:
        raise ValueError('A conferência deve se referir a uma data já ocorrida.')
    if decision not in ('confirmed', 'pending'):
        raise ValueError('Decisão de conferência inválida.')
    if decision == 'pending' and not note.strip():
        raise ValueError('Informe o motivo da pendência.')
    if set(changes) - {'city', 'contract', 'agency', 'electricians', 'vehicleCode', 'licensePlate', 'tracker', 'insurance', 'vehicleBlock'}:
        raise ValueError('Campo não permitido na conferência mensal.')
    changes = validate_changes(changes) if changes else {}
    ref = db.collection('dds_teams').document(review['teamKey'])
    monthly_ref = ref.collection(SUBCOLLECTION).document(month)
    audit_ref = ref.collection('assignment_decisions').document(review['id'])
    new_team = review['version'] is None
    if new_team and decision != 'confirmed':
        raise ValueError('Confirme os dados da equipe nova para cadastrá-la.')
    digest = hashlib.sha256(json.dumps([changes, effective_from, note, decision], sort_keys=True).encode()).hexdigest()

    @firestore.transactional
    def commit(transaction):
        audit = audit_ref.get(transaction=transaction)
        if audit.exists:
            if (audit.to_dict() or {}).get('digest') != digest:
                raise ReviewConflict('Esta revisão já foi salva com outra decisão. Atualize a comparação.')
            return {'ok': True, 'alreadySaved': True, 'teamKey': review['teamKey']}
        snap = ref.get(transaction=transaction)
        if (snap.update_time.isoformat() if snap.exists else None) != review['version']:
            raise ReviewConflict('O cadastro ou a conferência mudou. Atualize a comparação antes de salvar.')
        if new_team:
            trash_ref = db.collection('monitor/trash/dds_teams').document(ref.id)
            if trash_ref.get(transaction=transaction).exists:
                raise ReviewConflict('Esta equipe está na lixeira. Restaure o cadastro antes de confirmar a competência.')
        previous = latest_month(ref, month, transaction=transaction)
        newest = latest_month(ref, '2099-12', transaction=transaction)
        if record_version(previous) != review['monthVersion']:
            raise ReviewConflict('Os dados mensais mudaram. Atualize a comparação antes de salvar.')
        before = snap.to_dict() or {}
        current = month_values(previous, month, current_values(before))
        if decision == 'confirmed':
            record = build_month_record(month=month, effective_from=effective_from, current=current,
                                        changes=changes, previous=previous, actor=actor,
                                        note=note, observation=review['observation'])
        else:
            record = {**(previous or {}), 'monthKey': month, 'status': 'pending',
                      'values': current, 'closingValues': current, 'note': note.strip(), 'actorEmail': actor}
        record['confirmedAt'] = firestore.SERVER_TIMESTAMP
        if review.get('importContext'):
            record['importContext'] = review['importContext']
        patch = {'assignmentReviewedAt': firestore.SERVER_TIMESTAMP}
        # An old month's correction must never roll today's registry back.
        if decision == 'confirmed' and month == today[:7] and (not newest or newest['monthKey'] <= month):
            closing = record['closingValues']
            patch.update({k: closing[k] for k in ('city', 'contract', 'agency', 'electricians', 'vehicleCode', 'licensePlate', 'tracker', 'insurance', 'vehicleBlock') if k in closing})
            patch.update(cityBase=closing.get('city'), plate=closing.get('licensePlate'),
                         members=[p['fullName'] for p in closing.get('electricians', [])])
            names = {name.casefold() for name in patch['members']}
            if clean(before.get('motorista')).casefold() not in names:
                patch['motorista'] = None
            patch['coringas'] = [n for n in before.get('coringas', []) if isinstance(n, str) and n.casefold() in names]
        if review['observation'].get('teamId'):
            patch['rotalogTeamId'] = review['observation']['teamId']
        if new_team:
            from services.team_catalog_create import prepare_team
            values = record['closingValues']
            if not values.get('electricians'):
                raise ValueError('Informe a composição para cadastrar a equipe.')
            prepared = prepare_team({'empresa': review['empresa'], 'team': {**values, 'teamKey': ref.id},
                                     'electricians': values['electricians'], 'vehicleCode': values.get('vehicleCode')})
            transaction.create(ref, {**prepared, **patch, 'teamId': 'DDS-' + uuid.uuid4().hex.upper(),
                                     'createdByEmail': actor, 'createdAt': firestore.SERVER_TIMESTAMP,
                                     'updatedByEmail': actor, 'updatedAt': firestore.SERVER_TIMESTAMP,
                                     'origin': 'production_review'})
        else:
            transaction.set(ref, patch, merge=True)
        transaction.set(monthly_ref, record)
        transaction.set(audit_ref, {'decision': decision, 'monthKey': month, 'effectiveFrom': effective_from,
                                  'importContext': review.get('importContext'),
                                  'actorEmail': actor, 'before': current, 'after': record['values'],
                                  'note': note, 'observation': review['observation'], 'digest': digest,
                                  'decidedAt': firestore.SERVER_TIMESTAMP})
        return {'ok': True, 'teamKey': snap.id, 'monthKey': month, 'decision': decision}
    result = commit(db.transaction())
    clear_teams_cache()
    return result
