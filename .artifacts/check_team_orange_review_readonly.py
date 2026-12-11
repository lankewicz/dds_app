import os
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1] / 'dds-webtools'
sys.path.insert(0, str(root))
sys.path.insert(0, str(root / 'monitor'))
from services.team_orange_review import load_observation
from google.cloud import firestore
db = firestore.Client(project='dds-treinamentos')

result = load_observation('E2146')
print('teamId:', result['teamId'], 'source:', result['source'], 'date:', result['operationalDate'])
print('available:', result['available'])
print('people:', len(result['values']['electricians']), 'warnings:', len(result['warnings']))
data = db.collection('dds_teams').document('E2146').get().to_dict() or {}
print('workSchedule:', repr(data.get('workSchedule')))
