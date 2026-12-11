import os, json, gzip, re
from pathlib import Path
from google.cloud import storage
ROOT = Path(__file__).resolve().parents[1]
os.environ['GOOGLE_APPLICATION_CREDENTIALS'] = str(ROOT / 'firebase_config.json')
client = storage.Client(project='dds-treinamentos')
bucket = client.bucket('dds-treinamentos.firebasestorage.app')
base = 'dados/chicoeletro/rotalog/'
inventory = {}
for folder in ['quilometragem/diario/', 'eletricistas/diario/']:
    names = [blob.name for blob in client.list_blobs(bucket.name, prefix=base+folder) if re.search(r'/2026-\d{2}-\d{2}\.json\.gz$', blob.name)]
    inventory[folder] = sorted(names)
    print(folder, 'files', len(names), 'first', min(names) if names else None, 'last', max(names) if names else None)
raw=bucket.blob(base+'equipes/team-registry.json.gz').download_as_bytes(timeout=30)
registry=json.loads(gzip.decompress(raw) if raw[:2]==b'\x1f\x8b' else raw)
inventory['registry']=registry
crews=[row for team in registry.get('teams',{}).values() for row in team.get('crewHistory',[])]
print('identities',len(registry.get('teams',{})), 'crew_records',len(crews), 'first',min((str(r.get('observedAt')) for r in crews),default=None))
print('historyFiles_sample',next((t.get('historyFiles') for t in registry.get('teams',{}).values() if t.get('historyFiles')),None))
print('professional_sample',next((t.get('professionals',[])[:1] for t in registry.get('teams',{}).values() if t.get('professionals')),None))
output=ROOT/'.artifacts/historical-rtl-inventory.json'
output.write_text(json.dumps(inventory,ensure_ascii=False),encoding='utf-8')
print('saved',output)
