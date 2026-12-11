"""Read dated ROTALOG evidence for a competence, never the current index."""
from calendar import monthrange
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from functools import lru_cache
import json
import os
import time

from services.team_assignment_history import validate_month


@lru_cache(maxsize=8)
def _month_sources(bucket, root, month, cache_window):
    from bdo.services.rotalog_change_tracker import RotalogGcsSnapshotStore
    from google.cloud import storage
    client = storage.Client()
    prefix = root.rsplit('/', 1)[0]
    days = [f'{month}-{day:02d}' for day in range(1, monthrange(int(month[:4]), int(month[5:]))[1] + 1)]
    paths = [root + '/team-registry.json.gz']
    paths += [prefix + '/quilometragem/diario/' + day + '.json.gz' for day in days]
    paths += [prefix + '/eletricistas/diario/' + day + '.json.gz' for day in days]

    def read(path):
        try:
            store = RotalogGcsSnapshotStore(bucket, path, client_factory=lambda: client)
            return path, store.load_blob(path) or {}, False
        except Exception:
            return path, {}, True
    with ThreadPoolExecutor(max_workers=8) as pool:
        loaded = list(pool.map(read, paths))
    return loaded


def build_month_observation(team_key, month, accepted_id, sources, root):
    from services.team_orange_review import FIELDS, clean, people, merge_daily_summary, _stamp
    validate_month(month)
    values = {key: [] if key == 'electricians' else '' for key in FIELDS}
    result = {'teamId': accepted_id, 'monthKey': month, 'source': 'firebase_month',
              'values': values, 'available': {key: False for key in FIELDS},
              'provenance': {}, 'warnings': [], 'history': [], 'operationalDate': None, 'observedAt': None}
    registry_path = root + '/team-registry.json.gz'
    loaded = {path: payload for path, payload, _ in sources}
    registry = loaded.get(registry_path) or {}
    if sum(bool(failed) for _, _, failed in sources):
        result['warnings'].append('Algumas fontes do mês estão indisponíveis. Confira os campos sem informação.')
    expected = os.getenv('ROTALOG_EMPRESA', 'ChicoEletro').casefold()
    registry_company = clean(registry.get('company') or registry.get('empresa'))
    if registry_company and registry_company.casefold() != expected:
        registry = {}
        result['warnings'].append('Diretório de identidades de outra empresa ignorado.')
    candidates = []

    def in_month(day):
        from datetime import date
        try:
            return date.fromisoformat(day).isoformat() == day and day[:7] == month
        except (TypeError, ValueError):
            return False

    # Registry is an identity directory only: current fields are never evidence.
    def belongs(permanent, day):
        assignments = permanent.get('vehicleAssignments') or []
        if not assignments:
            return False
        return any(clean(a.get('vehicleCode')).upper() == team_key.upper()
                   and (not a.get('from') or str(a['from'])[:10] <= day)
                   and (not a.get('to') or day < str(a['to'])[:10]) for a in assignments)

    for identity, permanent in (registry.get('teams') or {}).items():
        if accepted_id and identity != accepted_id:
            continue
        for assignment in permanent.get('assignmentHistory') or []:
            day = clean(assignment.get('operationalDate')) or clean(assignment.get('observedAt'))[:10]
            vehicle = clean(assignment.get('vehicleCode')).upper()
            if not in_month(day) or (vehicle != team_key.upper() and not belongs(permanent, day)):
                continue
            meta = {'operationalDate': day, 'observedAt': assignment.get('observedAt'), 'reference': registry_path}
            mapped = {'city': clean(assignment.get('city') or assignment.get('cidadeBase')),
                      'contract': clean(assignment.get('contract') or assignment.get('contrato')),
                      'agency': clean(assignment.get('base')), 'vehicleCode': vehicle,
                      'tablet': clean(assignment.get('tablet')), 'electricians': people(assignment.get('electricians'))}
            candidates.append((meta, mapped, identity))
    identities = {identity for _, _, identity in candidates if identity}
    if not accepted_id and len(identities) == 1:
        result['teamId'] = identities.pop()
    elif not accepted_id and len(identities) > 1:
        result['warnings'].append('O código foi usado por mais de uma identidade no mês. Confira os períodos e o vínculo.')
    for path, payload, _ in sources:
        day = clean(payload.get('data'))
        company = clean(payload.get('empresa') or payload.get('empresaKey') or payload.get('company'))
        if not in_month(day) or (company and company.casefold() != expected):
            continue
        if '/quilometragem/diario/' in path:
            # Reuse shift parsing and simultaneous-row conflict detection.
            snapshot = {'teamKey': team_key, 'teamId': accepted_id or '', 'operationalDate': day}
            daily = {'teamId': accepted_id or '', 'values': {key: [] if key == 'electricians' else '' for key in FIELDS},
                     'available': {}, 'provenance': {}, 'warnings': []}
            daily = merge_daily_summary(daily, snapshot, registry, payload, path)
            result['warnings'].extend(daily['warnings'])
            for conflict in daily.get('conflicts', []):
                candidates.append((conflict, {conflict['field']: None}, ''))
            for key, value in daily['values'].items():
                if daily['available'].get(key):
                    candidates.append((daily['provenance'][key], {key: value}, ''))
        elif '/eletricistas/diario/' in path:
            for row in payload.get('registros') or []:
                if not isinstance(row, dict):
                    continue
                if clean(row.get('equipe')).upper() != team_key.upper():
                    continue
                if accepted_id and (registry.get('teams') or {}).get(accepted_id, {}).get('vehicleAssignments') and not belongs(registry['teams'][accepted_id], day):
                    continue
                crew = people(row.get('eletricistas'))
                if len(crew) == 2 and all(p['registration'] for p in crew) and len({p['registration'] for p in crew}) == 2:
                    candidates.append(({'operationalDate': day, 'reference': path}, {'electricians': crew}, ''))

    def signature(field, value):
        if field == 'electricians':
            value = sorted((p['registration'], p['fullName'].casefold()) for p in value)
        elif isinstance(value, str):
            value = value.casefold()
        return json.dumps(value, sort_keys=True, ensure_ascii=True)

    # Group values by field and observation time. Do not pick a winner by file order.
    grouped = {}
    for meta, mapped, _ in candidates:
        day = meta.get('operationalDate')
        if not in_month(day):
            continue
        for field, value in mapped.items():
            if value is not None and (not value or (field == 'electricians' and (len(value) != 2 or not all(p['registration'] for p in value) or len({p['registration'] for p in value}) != 2))):
                continue
            key = (field, day, _stamp(meta.get('observedAt')))
            grouped.setdefault(key, []).append((value, meta))
    last = {}
    for (field, day, stamp), items in sorted(grouped.items(), key=lambda item: (item[0][1], item[0][2], item[0][0])):
        signatures = {signature(field, value) for value, _ in items if value is not None}
        if len(signatures) != 1 or any(value is None for value, _ in items):
            result['values'][field] = [] if field == 'electricians' else ''
            result['available'][field] = False
            result['provenance'].pop(field, None)
            result['warnings'].append(f'Valores divergentes para {FIELDS[field]} em {day}. Confira manualmente.')
            continue
        value, meta = items[0]
        sig = signature(field, value)
        if last.get(field) != sig:
            result['history'].append({'field': field, 'label': FIELDS[field], 'value': deepcopy(value), **meta})
            last[field] = sig
        result['values'][field] = deepcopy(value)
        result['available'][field] = True
        result['provenance'][field] = meta
    dates = [meta['operationalDate'] for meta in result['provenance'].values()]
    result['operationalDate'] = max(dates) if dates else None
    result['warnings'] = list(dict.fromkeys(result['warnings']))
    if not dates:
        result['warnings'].append('Sem dados no ROTALOG nesta competência. Confirme o cadastro ou preencha manualmente.')
    return result


def load_month_observation(team_key, month, accepted_id=''):
    validate_month(month)
    root = os.getenv('ROTALOG_TEAM_STORAGE_PREFIX', 'dados/chicoeletro/rotalog/equipes').rstrip('/')
    bucket = os.getenv('DDS_BUCKET_NAME', 'dds-treinamentos.firebasestorage.app')
    sources = _month_sources(bucket, root, month, int(time.monotonic() // 180))
    return build_month_observation(team_key, month, accepted_id, sources, root)
