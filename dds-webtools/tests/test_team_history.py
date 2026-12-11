import sys
from pathlib import Path
from datetime import datetime, timezone
from unittest import TestCase
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'monitor'))
sys.path.insert(0, str(ROOT))
with patch('google.cloud.firestore.Client'):
    from services import team_history_service as service


class HistoryEntriesTests(TestCase):
    def test_vehicle_information_is_preserved_in_current_and_historical_values(self):
        team = {'plate': 'ABC1D23', 'tracker': 'TRACKSOLID', 'insurance': 'OK', 'vehicleBlock': 'Ativo',
                'teamType': 'NR-10', 'equipment': {'tablet': {'identifier': 'CA010', 'phoneNumber': '(46) 99927-0775'}}}
        current = service.current_profile(team)
        self.assertEqual(current['licensePlate'], 'ABC1D23')
        self.assertEqual(current['tablet'], 'CA010')
        self.assertEqual(current['tabletPhone'], '(46) 99927-0775')
        monthly = service.monthly_entry('2026-10', {'values': {'tracker': 'Rastreador antigo', 'insurance': 'Pendente', 'vehicleBlock': ''}})
        self.assertEqual(monthly['values']['tracker'], 'Rastreador antigo')
        self.assertEqual(monthly['values']['insurance'], 'Pendente')
        self.assertEqual(monthly['values']['vehicleBlock'], '')
        self.assertNotIn('tracker', service.monthly_entry('2026-09', {'values': {'city': 'A'}})['values'])

    def test_tracker_insurance_and_block_changes_have_before_and_after(self):
        entry = service.decision_entry('vehicle', {'before': {'tracker': 'A', 'insurance': 'Pendente'},
                    'after': {'tracker': 'TRACKSOLID', 'insurance': 'OK', 'vehicleBlock': 'Ativo'}})
        self.assertEqual({c['field'] for c in entry['changes']}, {'tracker', 'insurance', 'vehicleBlock'})
        self.assertEqual(next(c for c in entry['changes'] if c['field'] == 'tracker')['label'], 'Rastreador')

    def test_decision_exposes_changes_and_metadata_without_raw_observation(self):
        result = service.decision_entry('a', {'decision': 'confirmed', 'actorEmail': 'user@example.com',
            'decidedAt': datetime(2026, 11, 25, tzinfo=timezone.utc), 'monthKey': '2026-10',
            'effectiveFrom': '2026-10-15', 'importContext': {'fileName': 'outubro.xlsx', 'fileDigest': 'private'},
            'before': {'contract': '1'}, 'after': {'contract': '2', 'rotalogTeamId': 'internal'},
            'observation': {'private': 'raw'}, 'digest': 'internal'})
        self.assertEqual(result['changes'], [{'field': 'contract', 'label': 'Contrato', 'before': '1', 'after': '2'}])
        self.assertEqual(result['fileName'], 'outubro.xlsx')
        self.assertEqual(result['effectiveFrom'], '2026-10-15')
        self.assertNotIn('observation', result)
        self.assertNotIn('digest', result)

    def test_unchanged_confirmation_is_kept_and_months_preserve_periods(self):
        self.assertEqual(service.decision_entry('a', {'before': {'city': 'A'}, 'after': {'city': 'A'}})['changes'], [])
        data = {'monthKey': '2026-10', 'status': 'confirmed', 'inheritedFrom': '2026-09',
                'values': {'city': 'A', 'contract': '1', 'secret': 'hide'},
                'closingValues': {'city': 'B'},
                'periods': [{'from': '2026-10-01', 'untilExclusive': '2026-10-15', 'values': {'city': 'A'}},
                            {'from': '2026-10-15', 'values': {'city': 'B'}}]}
        result = service.monthly_entry('2026-10', data)
        self.assertEqual(result['values']['city'], 'A')
        self.assertEqual(result['closingValues']['city'], 'B')
        self.assertEqual(len(result['periods']), 2)
        self.assertNotIn('secret', result['values'])

    def test_missing_team_and_invalid_cursor_do_not_write(self):
        database = Mock()
        with patch.object(service, 'db', database), patch.object(service, 'get_team', return_value=None):
            with self.assertRaises(LookupError): service.read_history('missing')
        database.collection.assert_not_called()
        with patch.object(service, 'db', database), patch.object(service, 'get_team', return_value={'teamKey': 'E2277'}):
            with self.assertRaises(ValueError): service.read_history('E2277', '../another-team')
        database.transaction.assert_not_called()

    def test_pagination_stays_inside_team_and_preserves_unchanged_decisions(self):
        ref, audits, months, database = Mock(), Mock(), Mock(), Mock()
        database.collection.return_value.document.return_value = ref
        ref.collection.side_effect = lambda name: audits if name == 'assignment_decisions' else months
        snapshots = []
        for name in ['new', 'older', 'next']:
            snap = Mock(); snap.id = name; snap.to_dict.return_value = {'decision': 'confirmed'}; snapshots.append(snap)
        audits.order_by.return_value.limit.return_value.stream.return_value = snapshots
        months.order_by.return_value.limit.return_value.stream.return_value = []
        with patch.object(service, 'db', database), patch.object(service, 'get_team', return_value={'teamKey': 'E2277'}):
            result = service.read_history('e2277', limit=2)
        self.assertEqual(result['nextCursor'], 'older')
        self.assertEqual([entry['id'] for entry in result['decisions']], ['new', 'older'])
        database.collection.return_value.document.assert_called_once_with('E2277')
        ref.set.assert_not_called()
        database.transaction.assert_not_called()


class RtlHistoryTests(TestCase):
    def registry(self):
        def observation(day, code, ids=('1', '2')):
            return {'vehicleCode': code, 'shiftReference': day + ' | 08:00 - 18:00', 'professionalIds': list(ids)}
        return {'teams': {'identity': {'professionals': [
            {'professionalId': '1', 'registration': '353586', 'fullName': 'Valdir'},
            {'professionalId': '2', 'registration': '355201', 'fullName': 'Daiane'}],
            'crewHistory': [observation('29/10/2026', 'E2277'), observation('30/10/2026', 'E2277'),
                            observation('30/10/2026', 'E4A74'), observation('02/11/2026', 'E4A74')],
            'vehicleAssignments': [{'vehicleCode': 'E9999', 'from': '2026-10-01'}]}}}

    def test_same_crew_in_other_code_is_observation_not_approved_transfer(self):
        result = service.rtl_segments(self.registry(), 'E2277', '2026-06-01', '2026-11-25')
        self.assertEqual(len(result['segments']), 3)
        self.assertTrue(all(item['status'] == 'observed' for item in result['segments']))
        transition = next(item for item in result['segments'] if item['sameDayMultipleCodes'])
        self.assertEqual(transition['codes'], ['E2277', 'E4A74'])
        self.assertEqual(transition['firstObserved'], '2026-10-30')
        self.assertNotIn('E9999', str(result['segments']))

    def test_period_filter_excludes_future_month_and_unknown_code_is_empty(self):
        result = service.rtl_segments(self.registry(), 'E2277', '2026-10-01', '2026-10-31')
        self.assertTrue(all(item['lastObserved'] <= '2026-10-31' for item in result['segments']))
        self.assertEqual(service.rtl_segments(self.registry(), 'E0000', '2026-10-01', '2026-10-31')['segments'], [])

    def test_old_code_can_show_same_crew_in_new_code_during_later_period(self):
        result = service.rtl_segments(self.registry(), 'E2277', '2026-11-01', '2026-11-25')
        self.assertEqual(len(result['segments']), 1)
        self.assertEqual(result['segments'][0]['codes'], ['E4A74'])
        self.assertEqual(result['segments'][0]['observedMonths'], ['2026-11'])

    def test_missing_dates_and_name_only_aliases_are_not_transfer_evidence(self):
        registry = self.registry()
        registry['teams']['identity']['crewHistory'] = [
            {'vehicleCode': 'E2277', 'observedAt': '2026-10-01', 'professionalIds': ['1', '2']},
            {'vehicleCode': 'E2277', 'shiftReference': '01/10/2026 | 08:00', 'professionalIds': ['NAME:VALDIR', 'NAME:DAIANE']}]
        self.assertEqual(service.rtl_segments(registry, 'E2277', '2026-10-01', '2026-10-31')['segments'], [])

    def test_invalid_range_is_rejected_before_reading_cloud_sources(self):
        with patch.object(service, '_registry') as source:
            for start, end in [('2026-13-01', '2026-11-25'), ('2026-11-25', '2026-06-01'), ('2020-01-01', '2026-11-25')]:
                with self.assertRaises(ValueError): service.read_rtl_history('E2277', start, end)
        source.assert_not_called()


class HistoryRouteTests(TestCase):
    @classmethod
    def setUpClass(cls):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        with patch('google.cloud.firestore.Client'):
            from monitor.routes.team_form_routes import router
        app = FastAPI(); app.include_router(router)
        cls.client = TestClient(app)

    def test_history_is_read_only_json_and_not_cacheable(self):
        payload = {'team': {'teamKey': 'E2277'}, 'decisions': [], 'months': [], 'nextCursor': None}
        with patch.object(service, 'read_history', return_value=payload) as read:
            response = self.client.get('/api/teams/E2277/history?limit=10')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers['cache-control'], 'no-store')
        self.assertEqual(response.json()['team']['teamKey'], 'E2277')
        read.assert_called_once_with('E2277', None, 10)

    def test_missing_team_invalid_input_and_unavailable_rtl_have_distinct_errors(self):
        with patch.object(service, 'read_history', side_effect=LookupError('Equipe não encontrada')):
            self.assertEqual(self.client.get('/api/teams/E2277/history').status_code, 404)
        self.assertEqual(self.client.get('/api/teams/E2277/history?limit=101').status_code, 422)
        self.assertEqual(self.client.get('/api/teams/E2277/history/rotalog?start=bad&end=2026-11-25').status_code, 422)
        with patch.object(service, 'read_rtl_history', side_effect=RuntimeError('private details')):
            response = self.client.get('/api/teams/E2277/history/rotalog?start=2026-06-01&end=2026-11-25')
        self.assertEqual(response.status_code, 503)
        self.assertNotIn('private details', response.text)

    def test_rtl_is_a_separate_read_only_source(self):
        with patch.object(service, 'read_rtl_history', return_value={'segments': [], 'scope': 'observações'}) as read:
            response = self.client.get('/api/teams/E2277/history/rotalog?start=2026-06-01&end=2026-11-25')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers['cache-control'], 'no-store')
        read.assert_called_once_with('E2277', '2026-06-01', '2026-11-25')
