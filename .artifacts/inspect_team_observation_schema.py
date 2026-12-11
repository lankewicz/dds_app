import gzip
import json
from google.cloud import storage

bucket = storage.Client(project='dds-treinamentos').bucket('dds-treinamentos.firebasestorage.app')
for path in ['dados/chicoeletro/rotalog/equipes/team-registry.json.gz', 'dados/chicoeletro/rotalog/equipes/current/index.json.gz']:
    try:
        raw = bucket.blob(path).download_as_bytes()
        data = json.loads(gzip.decompress(raw) if raw[:2] == b'\x1f\x8b' else raw)
        teams = data.get('teams', data.get('equipes', {}))
        sample = next(iter(teams.values()), {})
        if 'teams' in data:
            sample = next((t for t in teams.values() if t.get('teamId') == 'TEAM-538CA0DEF2B9'), sample)
            sample = {k: sample.get(k) for k in ['teamId', 'updatedAt'] } | {'lastAssignment': (sample.get('assignmentHistory') or [None])[-1], 'keys': list(sample)}
        print(path, 'envelope', list(data), 'teamCount', len(teams), 'sample', json.dumps(sample, ensure_ascii=True)[:5000])
    except Exception as exc:
        print(path, type(exc).__name__, str(exc)[:120])
