import sys
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'monitor'))


class TeamCatalogSaveTests(TestCase):
    def test_metadata_is_trimmed_can_be_cleared_and_invalidates_cache(self):
        with patch('google.cloud.firestore.Client'):
            from services import teams_service as service
        ref = Mock()
        snapshot = ref.get.return_value
        snapshot.exists = True
        snapshot.id = 'stable-team-id'
        snapshot.to_dict.return_value = {'contract': 'old', 'city': 'old city'}
        fake_db = Mock()
        fake_db.collection.return_value.document.return_value = ref
        with patch.object(service, 'db', fake_db), patch.object(service, 'get_team', return_value={}), patch.object(service, 'clear_teams_cache') as clear:
            service.save_team('stable-team-id', {'contract': '  new  ', 'city': ''}, consolidate=False)
        saved = ref.set.call_args.args[0]
        self.assertEqual(saved['contract'], 'new')
        self.assertEqual(saved['city'], '')
        self.assertNotIn('agency', saved)
        self.assertEqual(saved['teamKey'], 'stable-team-id')
        clear.assert_called_once()

    def test_old_client_omitting_metadata_preserves_existing_fields(self):
        from schemas.team_form_schema import TeamBasePayload
        with patch('google.cloud.firestore.Client'):
            from services import teams_service as service
        ref = Mock()
        ref.get.return_value.exists = True
        ref.get.return_value.id = 'stable-team-id'
        ref.get.return_value.to_dict.return_value = {'contract': 'existing'}
        fake_db = Mock()
        fake_db.collection.return_value.document.return_value = ref
        payload = TeamBasePayload(teamKey='stable-team-id', displayName='Equipe').model_dump()
        with patch.object(service, 'db', fake_db), patch.object(service, 'get_team', return_value={}):
            service.save_team('stable-team-id', payload, consolidate=False)
        self.assertNotIn('contract', ref.set.call_args.args[0])

    def test_text_edit_does_not_replace_structured_work_schedule(self):
        from services import teams_service as service
        ref = Mock()
        ref.get.return_value.exists = True
        ref.get.return_value.id = 'stable-team-id'
        ref.get.return_value.to_dict.return_value = {'workSchedule': {'days': []}}
        fake_db = Mock()
        fake_db.collection.return_value.document.return_value = ref
        with patch.object(service, 'db', fake_db), patch.object(service, 'get_team', return_value={}):
            service.save_team('stable-team-id', {'workSchedule': '08:00 às 18:00'}, consolidate=False)
        self.assertNotIn('workSchedule', ref.set.call_args.args[0])
        self.assertEqual(ref.set.call_args.args[0]['workScheduleNote'], '08:00 às 18:00')
