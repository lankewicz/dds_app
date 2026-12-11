import gzip
import json
from google.cloud import storage

blob = storage.Client(project='dds-treinamentos').bucket('dds-treinamentos.firebasestorage.app').blob('dados/chicoeletro/rotalog/events/current/index.json.gz')
raw = blob.download_as_bytes(timeout=45)
data = json.loads(gzip.decompress(raw) if raw[:2] == b'\x1f\x8b' else raw)
events = [event for event in data.get('items', []) if event.get('teamKey') == 'E3F39']
print('updatedAt', data.get('updatedAt'))
for event in sorted(events, key=lambda e: e.get('occurredAt', ''), reverse=True)[:12]:
    print({key: event.get(key) for key in ('teamKey', 'occurredAt', 'status', 'type', 'protocol')})
