"""Read-only history: decisions and monthly snapshots, separately from RTL evidence."""
from datetime import date
from functools import lru_cache
import os
import re
import time

from google.cloud import firestore
from services.firestore_client import db
from services.teams_service import get_team

LABELS = {'city': 'Cidade/base', 'cityBase': 'Cidade/base', 'contract': 'Contrato',
          'agency': 'Agência', 'electricians': 'Eletricistas', 'members': 'Integrantes',
          'vehicleCode': 'Veículo/código', 'licensePlate': 'Placa', 'plate': 'Placa',
          'workSchedule': 'Escala', 'workScheduleNote': 'Descrição da escala',
          'equipment': 'Equipamentos', 'tablet': 'Tablet', 'tabletPhone': 'Telefone do tablet',
          'motorista': 'Motorista', 'coringas': 'Coringas', 'tracker': 'Rastreador',
          'insurance': 'Seguro', 'vehicleBlock': 'Bloqueio', 'teamType': 'Tipo', 'base': 'Base'}


def iso(value):
    return value.isoformat() if hasattr(value, 'isoformat') else str(value) if value else None


def public_values(values):
    return {key: value for key, value in (values or {}).items() if key in LABELS}


def current_profile(team):
    """Current registry only. Never use these values to fill older snapshots."""
    values = public_values(team)
    tablet = (team.get('equipment') or {}).get('tablet') or {}
    values.update(city=team.get('city') or team.get('cityBase'),
                  licensePlate=team.get('licensePlate') or team.get('plate'),
                  tablet=tablet.get('identifier') or team.get('tablet'),
                  tabletPhone=tablet.get('phoneNumber') or team.get('tabletPhone'))
    return values


def decision_entry(key, data):
    before, after = data.get('before') or {}, data.get('after') or {}
    changes = [{'field': field, 'label': label, 'before': before.get(field), 'after': after[field]}
               for field, label in LABELS.items() if field in after and before.get(field) != after[field]
               and not (field == 'members' and 'electricians' in after)]
    return {'id': key, 'decision': data.get('decision'), 'recordedAt': iso(data.get('decidedAt')),
            'actor': data.get('actorEmail'), 'monthKey': data.get('monthKey'),
            'effectiveFrom': data.get('effectiveFrom'), 'note': data.get('note') or '',
            'fileName': (data.get('importContext') or {}).get('fileName'), 'changes': changes}


def monthly_entry(key, data):
    return {'monthKey': data.get('monthKey') or key, 'status': data.get('status'),
            'recordedAt': iso(data.get('confirmedAt')), 'actor': data.get('actorEmail'),
            'effectiveFrom': data.get('effectiveFrom'), 'inheritedFrom': data.get('inheritedFrom'),
            'frozenByImport': bool(data.get('frozenByImport')), 'note': data.get('note') or '',
            'fileName': (data.get('importContext') or {}).get('fileName'),
            'values': public_values(data.get('values')), 'closingValues': public_values(data.get('closingValues')),
            'periods': [{'from': p.get('from'), 'untilExclusive': p.get('untilExclusive'),
                         'values': public_values(p.get('values'))} for p in data.get('periods') or []]}


def read_history(team_key, cursor=None, limit=30):
    team = get_team(team_key)
    if not team:
        raise LookupError('Equipe não encontrada no cadastro.')
    ref = db.collection('dds_teams').document(team['teamKey'])
    query = ref.collection('assignment_decisions').order_by('decidedAt', direction=firestore.Query.DESCENDING)
    if cursor:
        if '/' in cursor or len(cursor) > 200:
            raise ValueError('Página de histórico inválida.')
        previous = ref.collection('assignment_decisions').document(cursor).get()
        if not previous.exists:
            raise ValueError('Página de histórico não encontrada. Recarregue a consulta.')
        query = query.start_after(previous)
    snapshots = list(query.limit(limit + 1).stream())
    months = list(ref.collection('assignment_months').order_by('monthKey', direction=firestore.Query.DESCENDING).limit(121).stream())
    return {'team': {**current_profile(team), 'teamKey': team['teamKey'], 'displayName': team.get('displayName'),
                     'city': team.get('city') or team.get('cityBase'), 'contract': team.get('contract'),
                     'vehicleCode': team.get('vehicleCode'), 'members': team.get('members') or []},
            'decisions': [decision_entry(s.id, s.to_dict() or {}) for s in snapshots[:limit]],
            'nextCursor': snapshots[limit - 1].id if len(snapshots) > limit else None,
            'months': [monthly_entry(s.id, s.to_dict() or {}) for s in months[:120]],
            'monthsTruncated': len(months) > 120,
            'scope': 'Decisões da conferência e vínculos mensais salvos. Edições por outras telas podem não estar registradas nesta fonte.'}


@lru_cache(maxsize=2)
def _registry(bucket, root, window):
    from bdo.services.rotalog_change_tracker import RotalogGcsSnapshotStore
    return RotalogGcsSnapshotStore(bucket, root + '/team-registry.json.gz').load()


def rtl_segments(registry, team_key, start, end):
    """Group observations, never treat polling timestamps as vehicle transfers."""
    from datetime import datetime
    from collections import defaultdict
    events = {}
    wanted = set()
    dated = []
    for identity, team in (registry.get('teams') or {}).items():
        professionals = {str(p.get('professionalId')): p for p in team.get('professionals') or []}
        for item in team.get('crewHistory') or []:
            reference = str(item.get('shiftReference') or '')
            match = re.search(r'\d{2}/\d{2}/\d{4}', reference)
            try:
                day = datetime.strptime(match.group(), '%d/%m/%Y').date().isoformat() if match else None
            except ValueError:
                day = None
            if not day:
                continue
            dated.append(day)
            crew = {}
            for pid in item.get('professionalIds') or []:
                person = professionals.get(str(pid), {})
                registration = str(person.get('registration') or pid)
                if re.fullmatch(r'\d+', registration):
                    crew[registration] = person.get('fullName') or registration
            code = str(item.get('vehicleCode') or '').upper()
            if len(crew) != 2 or not re.fullmatch(r'E[A-Z0-9]{3,7}', code):
                continue
            if code == team_key.upper():
                wanted.add(tuple(sorted(crew)))
            if not start <= day <= end:
                continue
            key = (tuple(sorted(crew)), day, code)
            event = events.setdefault(key, {'day': day, 'code': code, 'crew': crew, 'references': []})
            if reference not in event['references']:
                event['references'].append(reference)
    grouped = defaultdict(lambda: defaultdict(list))
    for (crew, day, code), event in events.items():
        if crew in wanted:
            grouped[crew][day].append(event)
    segments = []
    for crew, days in grouped.items():
        current = None
        for day, observations in sorted(days.items()):
            codes = sorted({e['code'] for e in observations})
            if current is None or current['codes'] != codes or (date.fromisoformat(day) - date.fromisoformat(current['lastObserved'])).days > 30:
                current = {'codes': codes, 'firstObserved': day, 'lastObserved': day, 'observedDays': 0,
                           'members': [{'registration': reg, 'fullName': observations[0]['crew'][reg]} for reg in crew],
                           'references': [], 'observedMonths': [], 'status': 'observed', 'sameDayMultipleCodes': len(codes) > 1}
                segments.append(current)
            current['lastObserved'] = day
            current['observedDays'] += 1
            if day[:7] not in current['observedMonths']:
                current['observedMonths'].append(day[:7])
            for event in observations:
                for reference in event['references']:
                    if len(current['references']) < 8 and reference not in current['references']:
                        current['references'].append(reference)
    segments.sort(key=lambda s: (s['lastObserved'], s['firstObserved']), reverse=True)
    return {'segments': segments[:300], 'truncated': len(segments) > 300,
            'source': 'Histórico de formações publicado pelo RTL',
            'sourceFirstDay': min(dated) if dated else None, 'sourceLastDay': max(dated) if dated else None,
            'start': start, 'end': end,
            'scope': 'Datas de observações, não vigências confirmadas. Outros códigos aparecem quando as mesmas duas matrículas foram observadas neles. Não confirma transferências. Resumos diários e arquivos XLS não estão incluídos nesta aba.'}


def read_rtl_history(team_key, start, end):
    try:
        first, last = date.fromisoformat(start), date.fromisoformat(end)
    except ValueError as exc:
        raise ValueError('Informe datas válidas para o histórico RTL.') from exc
    if first > last or (last - first).days > 366:
        raise ValueError('Escolha um período de até 366 dias, com início anterior ao fim.')
    team = get_team(team_key)
    if not team:
        raise LookupError('Equipe não encontrada no cadastro.')
    root = os.getenv('ROTALOG_TEAM_STORAGE_PREFIX', 'dados/chicoeletro/rotalog/equipes').rstrip('/')
    data = _registry(os.getenv('DDS_BUCKET_NAME', 'dds-treinamentos.firebasestorage.app'), root, int(time.monotonic() // 180))
    company = data.get('company') or data.get('empresa')
    if company and str(company).casefold() != os.getenv('ROTALOG_EMPRESA', 'ChicoEletro').casefold():
        raise ValueError('A fonte RTL pertence a outra empresa.')
    return rtl_segments(data, team['teamKey'], start, end)
