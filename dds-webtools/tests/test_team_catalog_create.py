import copy
import sys
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'monitor'))
with patch('google.cloud.firestore.Client'):
    from services import team_catalog_create as service


class ManualTeamCreateTests(TestCase):
    def setUp(self):
        self.payload = {'requestId': '1d616c41-5e0f-48f1-9c7f-253977675701', 'empresa': 'ChicoEletro',
                        'team': {'teamKey': ' e4a62 ', 'displayName': 'Nova equipe', 'agency': 'BSCCEL',
                                 'workSchedule': '08:00 às 18:00', 'equipment': {'tablet': {'identifier': 'CA123'}}},
                        'electricians': [{'fullName': 'Pessoa Um', 'registration': ''}], 'vehicleCode': 'E4000'}
        self.ref, self.trash, self.transaction, self.db = Mock(), Mock(), Mock(), Mock()
        self.ref.get.return_value.exists = False
        self.trash.get.return_value.exists = False
        def collection(name):
            result = Mock()
            result.document.return_value = self.ref if name == 'dds_teams' else self.trash
            return result
        self.db.collection.side_effect = collection
        self.db.transaction.return_value = self.transaction

    def create(self):
        with patch.object(service, 'db', self.db), patch.object(service, 'get_team', return_value=None), patch.object(service, 'clear_teams_cache'), patch.object(service.firestore, 'transactional', side_effect=lambda f: f):
            return service.create_team(self.payload, 'writer@example.com')

    def test_prepares_partial_manual_data_without_operational_status_or_fake_rota_identity(self):
        prepared = service.prepare_team(self.payload)
        self.assertEqual(prepared['teamKey'], 'E4A62')
        self.assertEqual(prepared['vehicleCode'], 'E4000')
        self.assertEqual(prepared['members'], ['Pessoa Um'])
        self.assertNotIn('rotalogTeamId', prepared)
        self.assertNotIn('estado', prepared)
        self.assertNotIn('workSchedule', prepared)
        self.assertEqual(prepared['workScheduleNote'], '08:00 às 18:00')
        self.assertEqual(prepared['equipment']['tablet']['identifier'], 'CA123')

    def test_creation_and_audit_are_atomic_and_keep_code_separate_from_identity(self):
        self.assertTrue(self.create()['ok'])
        created = self.transaction.create.call_args.args[1]
        self.assertTrue(created['teamId'].startswith('DDS-'))
        self.assertEqual(created['teamKey'], 'E4A62')
        self.assertEqual(created['createdByEmail'], 'writer@example.com')
        self.assertEqual(self.transaction.set.call_args.args[1]['action'], 'CREATE')

    def test_duplicate_and_trashed_codes_are_rejected_without_overwriting(self):
        self.ref.get.return_value.exists = True
        self.ref.get.return_value.to_dict.return_value = {'agency': 'KEEP'}
        with self.assertRaises(service.TeamAlreadyExists):
            self.create()
        self.transaction.create.assert_not_called()
        self.transaction.set.assert_not_called()
        self.ref.get.return_value.exists = False
        self.trash.get.return_value.exists = True
        with self.assertRaises(service.TeamAlreadyExists):
            self.create()
        self.transaction.create.assert_not_called()

    def test_retry_is_idempotent_but_changed_payload_cannot_overwrite_created_team(self):
        self.create()
        created = self.transaction.create.call_args.args[1]
        self.transaction.reset_mock()
        self.ref.get.return_value.exists = True
        self.ref.get.return_value.to_dict.return_value = created
        self.assertTrue(self.create()['alreadyCreated'])
        self.transaction.create.assert_not_called()
        self.payload['team']['agency'] = 'OTHER'
        with self.assertRaises(service.TeamAlreadyExists):
            self.create()

    def test_invalid_code_company_and_duplicate_people_are_rejected(self):
        bad = copy.deepcopy(self.payload); bad['team']['teamKey'] = '../other'
        with self.assertRaises(ValueError): service.prepare_team(bad)
        bad = copy.deepcopy(self.payload); bad['empresa'] = 'other-company'
        with self.assertRaises(ValueError): service.prepare_team(bad)
        bad = copy.deepcopy(self.payload); bad['electricians'] *= 2
        with self.assertRaises(ValueError): service.prepare_team(bad)

    def test_registered_legacy_case_variant_is_not_duplicated(self):
        with patch.object(service, 'get_team', return_value={'teamKey': 'e4a62'}):
            with self.assertRaises(service.TeamAlreadyExists):
                service.create_team(self.payload, 'writer@example.com')
