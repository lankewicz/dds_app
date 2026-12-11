import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1] / 'dds-webtools'
sys.path.insert(0, str(root))
sys.path.insert(0, str(root / 'monitor'))
from services.team_orange_review import load_observation

for key, expected in [('E3547', 'BSCCEL'), ('E3548', 'BSCPTO')]:
    result = load_observation(key)
    print(key, 'agency', result['values']['agency'], 'contract', result['values']['contract'],
          'available', result['available']['agency'], 'origin', result['provenance']['agency'])
    assert result['values']['agency'] == expected, key + ': base não corresponde ao resumo verificado'
    assert result['available']['agency']
    assert '/quilometragem/diario/' in result['provenance']['agency']['reference']
