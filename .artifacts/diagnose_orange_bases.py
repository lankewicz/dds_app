import gzip
import json
from datetime import date, timedelta
from google.cloud import storage, firestore

bucket = storage.Client(project='dds-treinamentos').bucket('dds-treinamentos.firebasestorage.app')
root = 'dados/chicoeletro/rotalog'
def read(path):
    try:
        raw = bucket.blob(path).download_as_bytes(timeout=45)
        return json.loads(gzip.decompress(raw) if raw[:2] == b'\x1f\x8b' else raw)
    except Exception as exc:
        print('READ_ERROR', path, type(exc).__name__)
        return {}

index = read(root + '/equipes/current/index.json.gz')
registry = read(root + '/equipes/team-registry.json.gz')
snapshots = index.get('equipes', {})
db = firestore.Client(project='dds-treinamentos')
days = set()
for key in ('E3547', 'E3548'):
    snap = snapshots.get(key, {})
    team = (registry.get('teams') or {}).get(snap.get('teamId'), {})
    official = db.collection('dds_teams').document(key).get().to_dict() or {}
    print('TEAM', key, 'FIREBASE', {k: official.get(k) for k in ('agency', 'city', 'rotalogTeamId')})
    print('SNAPSHOT', key, json.dumps(snap, ensure_ascii=True)[:4500])
    assignments = team.get('assignmentHistory', [])
    print('REGISTRY', key, 'keys', list(team), 'latestAssignment', assignments[-1:] if assignments else [])
    day = snap.get('operationalDate')
    if day:
        days.update([day, (date.fromisoformat(day) - timedelta(days=1)).isoformat()])
for day in sorted(days, reverse=True):
    for folder in ('eventos', 'quilometragem'):
        path = f'{root}/{folder}/diario/{day}.json.gz'
        payload = read(path)
        print('DAILY_SCHEMA', day, folder, list(payload))
        rows = payload.get('registros') or []
        if folder == 'quilometragem':
            rows = (payload.get('resumoEquipes') or {}).get('registros') or rows
        for key in ('E3547', 'E3548'):
            found = [row for row in rows if isinstance(row, dict) and str(row.get('Veiculo') or row.get('veiculo') or row.get('equipe') or '').strip().upper() == key]
            print('DAILY_MATCH', day, folder, key, 'rows', len(found))
            if found:
                print('ROW_KEYS', list(found[-1]))
                print('ATTRIBUTES', json.dumps([{k: row.get(k) for k in ('Agencia', 'Agência', 'agencia', 'Contrato', 'contrato', 'Tablet', 'tablet', 'Data Referencia - Turno', 'turno', 'observedAt', 'data')} for row in found[-3:]], ensure_ascii=True))
