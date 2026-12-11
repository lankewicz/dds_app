import os
import sys
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'monitor'))
sys.path.insert(0, str(ROOT))
from services import team_month_observation as monthly
from services import team_import_context as context
with patch('google.cloud.firestore.Client'):
    from services import team_orange_review as review

BASE = 'dados/chicoeletro/rotalog'


class MonthlyObservationTests(TestCase):
    def summary(self, day, contract='111', **extra):
        return {'data': day, 'empresa': 'ChicoEletro', 'resumoEquipes': {'registros': [
            {'equipe': 'E2151', 'contrato': contract, 'agencia': 'BASE A',
             'turnoReferencia': day + ' | 08:00 - 18:00', **extra}]}}

    def build(self, payloads, registry=None, accepted_id=''):
        sources = [(BASE + '/equipes/team-registry.json.gz', registry or {}, False)]
        sources += [(BASE + '/quilometragem/diario/' + str(index) + '.json.gz', payload, False)
                    for index, payload in enumerate(payloads)]
        return monthly.build_month_observation('E2151', '2026-10', accepted_id, sources, BASE + '/equipes')

    def test_only_file_month_is_used_and_november_is_not_a_fallback(self):
        result = self.build([self.summary('2026-10-10', '111'), self.summary('2026-11-23', '999'), self.summary('2026-09-30', '000')])
        self.assertEqual(result['values']['contract'], '111')
        self.assertEqual(result['provenance']['contract']['operationalDate'], '2026-10-10')
        self.assertTrue(all(entry['operationalDate'].startswith('2026-10-') for entry in result['history']))

    def test_missing_month_stays_empty_even_with_newer_registry_and_summary(self):
        registry = {'teams': {'TEAM-1': {'city': 'Hoje', 'contract': '999', 'assignmentHistory': [
            {'operationalDate': '2026-11-23', 'observedAt': '2026-11-23T08:00:00-03:00', 'vehicleCode': 'E2151', 'base': 'NOVA'}]}}}
        result = self.build([self.summary('2026-11-23')], registry)
        self.assertFalse(any(result['available'].values()))
        self.assertIn('Sem dados no ROTALOG nesta competência.', result['warnings'][-1])

    def test_changes_within_month_are_kept_with_dates(self):
        result = self.build([self.summary('2026-10-01', '111'), self.summary('2026-10-15', '222'), self.summary('2026-10-31', '222')])
        changes = [item for item in result['history'] if item['field'] == 'contract']
        self.assertEqual([(item['operationalDate'], item['value']) for item in changes], [('2026-10-01', '111'), ('2026-10-15', '222')])
        self.assertEqual(result['values']['contract'], '222')
        self.assertEqual(result['provenance']['contract']['operationalDate'], '2026-10-31')

    def test_latest_conflicting_rows_cannot_silently_reuse_older_value(self):
        conflict = self.summary('2026-10-20', '222')
        conflict['resumoEquipes']['registros'] += self.summary('2026-10-20', '333')['resumoEquipes']['registros']
        result = self.build([self.summary('2026-10-01'), conflict])
        self.assertFalse(result['available']['contract'])
        self.assertEqual(result['values']['contract'], '')

    def test_foreign_company_and_other_vehicle_identity_are_not_evidence(self):
        payload = self.summary('2026-10-10'); payload['empresa'] = 'OutraEmpresa'
        self.assertFalse(any(self.build([payload])['available'].values()))
        registry = {'teams': {'TEAM-1': {'vehicleAssignments': [{'vehicleCode': 'E9999', 'from': '2026-10-01', 'to': None}]}}}
        self.assertFalse(any(self.build([self.summary('2026-10-10')], registry, 'TEAM-1')['available'].values()))

    def test_only_dated_registry_assignments_from_month_are_used(self):
        registry = {'teams': {'TEAM-1': {'assignmentHistory': [
            {'vehicleCode': 'E2151', 'observedAt': '2026-10-03T08:00:00-03:00', 'operationalDate': '2026-10-03', 'base': 'OUTUBRO'},
            {'vehicleCode': 'E2151', 'observedAt': '2026-11-03T08:00:00-03:00', 'operationalDate': '2026-11-03', 'base': 'NOVEMBRO'}]}}}
        result = self.build([], registry)
        self.assertEqual(result['values']['agency'], 'OUTUBRO')
        self.assertEqual(result['teamId'], 'TEAM-1')

    def test_month_loader_never_requests_current_index_or_other_months(self):
        monthly._month_sources.cache_clear()
        self.addCleanup(monthly._month_sources.cache_clear)
        with patch('google.cloud.storage.Client'), patch('bdo.services.rotalog_change_tracker.RotalogGcsSnapshotStore') as store:
            store.return_value.load_blob.return_value = {}
            monthly._month_sources('bucket', BASE + '/equipes', '2026-10', 1)
        paths = [call.args[0] for call in store.return_value.load_blob.call_args_list]
        self.assertEqual(len(paths), 63)
        self.assertTrue(all('2026-10-' in path or path.endswith('team-registry.json.gz') for path in paths))
        self.assertFalse(any('/current/' in path for path in paths))


class ImportContextTests(TestCase):
    def setUp(self):
        self.environment = patch.dict(os.environ, {'APP_SECRET_KEY': 'file-context-test'})
        self.environment.start(); self.addCleanup(self.environment.stop)
        self.analysis = {'detectedCompetencia': {'monthKey': '2026-10'}, 'fileName': 'outubro.xlsx', 'reviewTeams': [{'teamKey': 'E2151'}]}
        self.token = context.issue_context(self.analysis, 'file-digest')

    def test_context_binds_month_team_and_file(self):
        bound = context.read_context(self.token, 'e2151', '2026-10')
        self.assertEqual(bound, {'monthKey': '2026-10', 'fileName': 'outubro.xlsx', 'fileDigest': 'file-digest'})
        for key, month in [('E9999', '2026-10'), ('E2151', '2026-11')]:
            with self.assertRaises(ValueError):
                context.read_context(self.token, key, month)
        with self.assertRaises(ValueError):
            context.read_context(self.token + 'tampered', 'E2151', '2026-10')

    def test_bare_month_cannot_open_file_review(self):
        with patch.object(review, 'get_team') as get:
            with self.assertRaisesRegex(ValueError, 'arquivo de produção'):
                review.create_review('E2151', 'ChicoEletro', '2026-10')
        get.assert_not_called()

    def test_review_uses_historical_loader_with_the_file_month(self):
        ref, db = Mock(), Mock(); db.collection.return_value.document.return_value = ref
        ref.get.return_value.id = 'E2151'; ref.get.return_value.to_dict.return_value = {'rotalogTeamId': 'TEAM-1'}
        ref.get.return_value.update_time.isoformat.return_value = 'v1'
        observation = {'monthKey': '2026-10', 'values': {}, 'available': {}}
        with patch.object(review, 'db', db), patch.object(review, 'get_team', return_value={'teamKey': 'E2151'}), \
             patch.object(review, 'latest_month', return_value=None), patch.object(review, 'load_observation') as current, \
             patch.object(monthly, 'load_month_observation', return_value=observation) as historical:
            result = review.create_review('E2151', 'ChicoEletro', import_context=self.token)
        historical.assert_called_once_with('E2151', '2026-10', 'TEAM-1')
        current.assert_not_called()
        self.assertEqual(result['monthKey'], '2026-10')
        self.assertEqual(result['importContext']['fileName'], 'outubro.xlsx')
