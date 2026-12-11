import os, json, gzip
from pathlib import Path
from datetime import date, timedelta
from concurrent.futures import ThreadPoolExecutor
from google.cloud import storage

ROOT = Path(__file__).resolve().parents[1]
os.environ['GOOGLE_APPLICATION_CREDENTIALS'] = str(ROOT / 'firebase_config.json')
bucket = storage.Client(project='dds-treinamentos').bucket('dds-treinamentos.firebasestorage.app')
prefix = 'dados/chicoeletro/rotalog/'
targets = {'E2277', 'E3A74'}
days = [(date(2026, 10, 1) + timedelta(days=i)).isoformat() for i in range(56)]
paths = [prefix + 'quilometragem/diario/' + day + '.json.gz' for day in days]
paths += [prefix + 'eletricistas/diario/' + day + '.json.gz' for day in days]
paths += [prefix + 'equipes/team-registry.json.gz', prefix + 'equipes/current/index.json.gz']

def read(path):
    try:
        raw = bucket.blob(path).download_as_bytes(timeout=20, retry=None)
        return path, json.loads(gzip.decompress(raw) if raw[:2] == b'\x1f\x8b' else raw), None
    except Exception as exc:
        return path, {}, type(exc).__name__

with ThreadPoolExecutor(max_workers=8) as pool:
    loaded = list(pool.map(read, paths))
result = {'summary': [], 'personnel': [], 'identities': {}, 'current': {}, 'missing': [], 'errors': []}
all_rows = []
for path, payload, error in loaded:
    if error:
        result['missing' if error == 'NotFound' else 'errors'].append({'path': path, 'error': error})
        continue
    if '/quilometragem/' in path:
        for row in (payload.get('resumoEquipes') or {}).get('registros', []):
            entry = {'date': payload.get('data'), 'path': path, **row}
            all_rows.append(entry)
            if str(row.get('equipe', '')).upper() in targets:
                result['summary'].append(entry)
    elif '/eletricistas/' in path:
        for row in payload.get('registros', []):
            if str(row.get('equipe', '')).upper() in targets:
                result['personnel'].append({'date': payload.get('data'), 'path': path, **row})
    elif '/current/' in path:
        result['current'] = {key: value for key, value in payload.get('equipes', payload.get('snapshots', {})).items() if key.upper() in targets}
    else:
        for identity, team in payload.get('teams', {}).items():
            if any(str(a.get('vehicleCode', '')).upper() in targets for a in team.get('vehicleAssignments', []) + team.get('assignmentHistory', [])):
                result['identities'][identity] = team
registrations = {str(row.get(f'eletricista{i}Registro')) for row in result['summary'] for i in (1, 2) if row.get(f'eletricista{i}Registro')}
result['otherVehicles'] = [r for r in all_rows if str(r.get('equipe', '')).upper() not in targets and any(str(r.get(f'eletricista{i}Registro')) in registrations for i in (1, 2) if r.get(f'eletricista{i}Registro'))]
output = ROOT / '.artifacts/e2277-e3a74-analysis.json'
output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
print('Saved:', output)
print('Counts:', {key: len(value) for key, value in result.items()})
for key in sorted(targets):
    print('\nTEAM', key)
    previous = None
    for row in sorted((r for r in result['summary'] if str(r.get('equipe', '')).upper() == key), key=lambda r: (str(r['date']), str(r.get('turnoReferencia', '')))):
        fields = {k: row.get(k) for k in ('agencia','contrato','tablet','eletricista1Nome','eletricista1Registro','eletricista2Nome','eletricista2Registro')}
        signature = json.dumps(fields, sort_keys=True)
        if signature != previous:
            print(json.dumps({'date': row['date'], 'shift': row.get('turnoReferencia'), **fields}, ensure_ascii=True))
            previous = signature
for identity, team in result['identities'].items():
    print('IDENTITY', identity, json.dumps({k: team.get(k) for k in ('vehicleAssignments','assignmentHistory','crewHistory')}, ensure_ascii=True))
if result['errors']:
    print('ERRORS', result['errors'])
