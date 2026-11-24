import copy
import os
import sys
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'monitor'))
sys.path.insert(0, str(ROOT))
with patch('google.cloud.firestore.Client'):
    from services import team_orange_review as service


class ObservationTests(TestCase):
    def setUp(self):
        self.refs = {'registry': 'registry', 'index': 'index', 'personnel': 'personnel'}
        self.snapshot = {'teamId': 'TEAM-1', 'teamKey': 'E2146', 'operationalDate': '2026-11-03',
                         'updatedAt': '2026-11-03T15:00:00-03:00',
                         'conexao': {'identificadorEquipamento': 'CA010'},
                         'jornada': {'turno': {'inicio': '2026-11-03T08:00:00-03:00', 'vehicleCodeAtShiftOpen': 'E2146'}}}

    def build(self, registry=None, personnel=None):
        return service.build_observation(self.snapshot, registry or {}, personnel or {}, source='firebase', references=self.refs)

    def test_vehicle_and_tablet_are_independent_and_actual_shift_is_not_planned_schedule(self):
        observation = self.build()
        self.assertEqual(observation['values']['vehicleCode'], 'E2146')
        self.assertEqual(observation['values']['tablet'], 'CA010')
        self.assertEqual(observation['values']['workSchedule'], '')
        self.assertFalse(observation['available']['electricians'])
        self.assertEqual(observation['teamId'], 'TEAM-1')

    def test_assignment_base_and_people_have_their_own_date_and_preserve_newer_tablet(self):
        registry = {'teams': {'TEAM-1': {'assignmentHistory': [
            {'observedAt': '2026-11-02T08:00:00-03:00', 'operationalDate': '2026-11-02', 'base': 'BSCCEL',
             'tablet': 'CA009', 'electricians': [{'registration': '1', 'fullName': 'Um'}, {'registration': '2', 'fullName': 'Dois'}]}]}}}
        before = copy.deepcopy(registry)
        result = self.build(registry)
        self.assertEqual(result['values']['agency'], 'BSCCEL')
        self.assertEqual(result['provenance']['agency']['operationalDate'], '2026-11-02')
        self.assertEqual(result['provenance']['agency']['reference'], 'registry')
        self.assertEqual(result['values']['tablet'], 'CA010')
        self.assertTrue(result['available']['electricians'])
        self.assertEqual(result['provenance']['electricians']['operationalDate'], '2026-11-02')
        self.assertEqual(registry, before)

    def test_legacy_crew_uses_exact_professional_ids_not_entire_professional_history(self):
        registry = {'teams': {'TEAM-1': {'crewHistory': [{'observedAt': '2026-11-02T08:00:00-03:00', 'professionalIds': ['1', '2']}],
            'professionals': [{'professionalId': '1', 'registration': '1', 'fullName': 'Um'},
                              {'professionalId': '2', 'registration': '2', 'fullName': 'Dois'},
                              {'professionalId': '3', 'registration': '3', 'fullName': 'Antigo'}]}}}
        self.assertEqual([p['fullName'] for p in self.build(registry)['values']['electricians']], ['Um', 'Dois'])

    def test_daily_union_of_more_than_two_people_is_not_a_confirmed_crew(self):
        personnel = {'data': '2026-11-03', 'registros': [{'equipe': 'E2146', 'eletricistas': [
            {'registro': str(i), 'nome': 'Pessoa ' + str(i)} for i in range(3)]}]}
        self.assertFalse(self.build(personnel=personnel)['available']['electricians'])

    def test_missing_and_explicitly_unknown_are_not_removals(self):
        self.snapshot['agency'] = 'NÃO IDENTIFICADO'
        result = self.build()
        self.assertEqual(result['values']['agency'], '')
        self.assertFalse(result['available']['agency'])
        with self.assertRaises(ValueError):
            service.validate_changes({'agency': ''})
        with self.assertRaises(ValueError):
            service.validate_changes({'electricians': [{'fullName': 'Um', 'registration': '1'}]})

    def test_unsupported_fields_are_rejected_and_schedule_is_formatted(self):
        with self.assertRaises(ValueError):
            service.validate_changes({'teamKey': 'other-team'})
        self.assertEqual(service.schedule_text({'start': '08:00', 'end': '18:00'}), '08:00 às 18:00')
        self.assertEqual(service.schedule_text({'unknown': {}}), '')
        self.assertEqual(service.schedule_text({'days': [
            {'dayOfWeek': 1, 'isRestDay': True},
            {'dayOfWeek': 2, 'entry1': '08:00', 'exit1': '12:00', 'entry2': '14:00', 'exit2': '18:00'}]}),
            'Seg: folga · Ter: 08:00–12:00 / 14:00–18:00')

    def test_other_company_cannot_start_a_review(self):
        with patch.dict(os.environ, {'ROTALOG_EMPRESA': 'ChicoEletro'}), patch.object(service, 'get_team') as get:
            with self.assertRaises(ValueError):
                service.create_review('E2146', 'other-company')
        get.assert_not_called()


class DailySummaryTests(TestCase):
    setUp = ObservationTests.setUp
    build = ObservationTests.build
    def summary(self, key='E2146', agency='BSCCEL', reference='03/11/2026 | 08:00 - 18:00'):
        return {'data': '2026-11-03', 'empresa': 'ChicoEletro', 'collectedAt': '2026-11-04T06:00:00Z',
                'resumoEquipes': {'registros': [{'equipe': key, 'agencia': agency, 'contrato': '4600026988',
                    'tablet': '', 'turnoReferencia': reference}]}}

    def merge(self, payload, registry=None):
        result = self.build(registry)
        return service.merge_daily_summary(result, self.snapshot, registry or {}, payload, 'quilometragem/diario/2026-11-03.json.gz')

    def test_bases_e3547_e3548_are_read_without_assignment_history(self):
        for key, agency in [('E3547', 'BSCCEL'), ('E3548', 'BSCPTO')]:
            with self.subTest(team=key):
                self.snapshot['teamKey'] = key
                self.snapshot['operationalDate'] = '2026-11-04'
                result = self.merge(self.summary(key, agency))
                self.assertEqual(result['values']['agency'], agency)
                self.assertTrue(result['available']['agency'])
                self.assertEqual(result['values']['contract'], '4600026988')
                self.assertEqual(result['provenance']['agency']['operationalDate'], '2026-11-03')
                self.assertEqual(result['provenance']['agency']['observedAt'], '2026-11-03T08:00:00-03:00')
                self.assertEqual(result['provenance']['agency']['collectedAt'], '2026-11-04T06:00:00Z')

    def test_daily_summary_does_not_remove_missing_tablet_or_replace_newer_base(self):
        self.snapshot['agency'] = 'NEWER'
        self.snapshot['operationalDate'] = '2026-11-04'
        result = self.merge(self.summary())
        self.assertEqual(result['values']['agency'], 'NEWER')
        self.assertEqual(result['values']['tablet'], 'CA010')

    def test_multiple_shifts_use_latest_reference_instead_of_row_order(self):
        payload = self.summary(agency='NEW', reference='03/11/2026 | 14:00 - 19:00')
        payload['resumoEquipes']['registros'] += self.summary(agency='OLD')['resumoEquipes']['registros']
        self.assertEqual(self.merge(payload)['values']['agency'], 'NEW')

    def test_conflicting_rows_at_same_shift_are_not_confirmed(self):
        payload = self.summary()
        payload['resumoEquipes']['registros'] += self.summary(agency='OTHER')['resumoEquipes']['registros']
        result = self.merge(payload)
        self.assertFalse(result['available']['agency'])
        self.assertTrue(result['warnings'])

    def test_daily_summary_cannot_cross_company_or_vehicle_assignment(self):
        payload = self.summary()
        payload['empresa'] = 'Other'
        with self.assertRaises(ValueError):
            self.merge(payload)
        payload['empresa'] = 'ChicoEletro'
        registry = {'teams': {'TEAM-1': {'vehicleAssignments': [
            {'vehicleCode': 'E2146', 'from': '2026-11-04T08:00:00-03:00', 'to': None}]}}}
        self.assertFalse(self.merge(payload, registry)['available']['agency'])

    def test_yesterday_fallback_keeps_yesterday_date(self):
        fake_store = Mock()
        fake_store.load_blob.side_effect = lambda path: self.summary() if path.endswith('2026-11-03.json.gz') else {}
        clock = Mock()
        clock.now.return_value.date.return_value = service.date(2026, 11, 4)
        with patch.object(service, 'datetime', clock):
            payload, reference = service.load_summary(self.snapshot, {}, fake_store, 'dados/chicoeletro/rotalog/equipes', [])
        self.assertEqual(payload['data'], '2026-11-03')
        self.assertTrue(reference.endswith('2026-11-03.json.gz'))
        self.assertEqual(fake_store.load_blob.call_count, 2)

    def test_unknown_shift_time_does_not_become_publication_time(self):
        result = self.merge(self.summary(reference='03/11/2026'))
        self.assertNotIn('observedAt', result['provenance']['agency'])
        self.assertEqual(result['provenance']['agency']['operationalDate'], '2026-11-03')


class SaveReviewTests(TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {'APP_SECRET_KEY': 'review-test-secret'})
        self.env.start(); self.addCleanup(self.env.stop)
        self.review = {'id': 'decision-1', 'teamKey': 'stable-team', 'empresa': 'ChicoEletro',
                       'version': 'v1', 'observation': {'teamId': 'TEAM-1', 'source': 'firebase'}}
        self.token = service._signer().dumps(self.review)
        self.ref, self.audit, self.db, self.transaction = Mock(), Mock(), Mock(), Mock()
        self.db.collection.return_value.document.return_value = self.ref
        self.ref.collection.return_value.document.return_value = self.audit
        self.audit.get.return_value.exists = False
        self.ref.get.return_value.exists = True
        self.ref.get.return_value.id = 'stable-team'
        self.ref.get.return_value.update_time.isoformat.return_value = 'v1'
        self.ref.get.return_value.to_dict.return_value = {'agency': 'OLD', 'city': 'preserve'}
        self.db.transaction.return_value = self.transaction

    def save(self, changes):
        with patch.object(service, 'db', self.db), patch.object(service.firestore, 'transactional', side_effect=lambda f: f), patch.object(service, 'clear_teams_cache'):
            return service.save_review(self.token, changes, 'writer@example.com')

    def test_only_selected_field_is_written_with_atomic_audit_and_stable_identity(self):
        self.assertTrue(self.save({'agency': 'NEW'})['ok'])
        writes = self.transaction.set.call_args_list
        self.assertEqual(writes[0].args[1], {'agency': 'NEW', 'rotalogTeamId': 'TEAM-1'})
        self.assertEqual(writes[1].args[1]['actorEmail'], 'writer@example.com')
        self.assertEqual(writes[1].args[1]['decision'], 'accepted')
        self.assertEqual(writes[1].args[1]['before']['agency'], 'OLD')
        self.assertNotIn('city', writes[0].args[1])

    def test_concurrent_change_is_rejected_before_any_write(self):
        self.ref.get.return_value.update_time.isoformat.return_value = 'v2'
        with self.assertRaises(service.ReviewConflict):
            self.save({'agency': 'NEW'})
        self.transaction.set.assert_not_called()

    def test_retry_is_idempotent_but_cannot_change_existing_decision(self):
        self.save({'agency': 'NEW'})
        digest = self.transaction.set.call_args_list[-1].args[1]['digest']
        self.transaction.reset_mock()
        self.audit.get.return_value.exists = True
        self.audit.get.return_value.to_dict.return_value = {'digest': digest}
        self.assertTrue(self.save({'agency': 'NEW'})['alreadySaved'])
        self.transaction.set.assert_not_called()
        with self.assertRaises(service.ReviewConflict):
            self.save({'agency': 'OTHER'})

    def test_tampered_token_cannot_write(self):
        self.token += 'tampered'
        with self.assertRaises(service.ReviewConflict):
            self.save({'agency': 'NEW'})
        self.transaction.set.assert_not_called()

    def test_tablet_change_preserves_other_equipment_and_adds_history(self):
        self.ref.get.return_value.to_dict.return_value = {'equipment': {'tablet': {'imei': 'keep'}, 'cameraCopel': {'serial': 'camera'}}}
        self.save({'tablet': 'CA123'})
        patch_value = next(call.args[1] for call in self.transaction.set.call_args_list if call.args[0] is self.ref)
        self.assertEqual(patch_value['equipment']['tablet']['imei'], 'keep')
        self.assertEqual(patch_value['equipment']['cameraCopel']['serial'], 'camera')
        self.assertEqual(patch_value['tablet'], 'CA123')

    def test_schedule_description_preserves_native_app_schedule(self):
        schedule = {'days': [{'dayOfWeek': 1, 'entry1': '08:00', 'exit1': '12:00'}]}
        self.ref.get.return_value.to_dict.return_value = {'workSchedule': schedule}
        self.save({'workSchedule': '08:00 às 18:00'})
        value = self.transaction.set.call_args_list[0].args[1]
        self.assertNotIn('workSchedule', value)
        self.assertEqual(value['workScheduleNote'], '08:00 às 18:00')
