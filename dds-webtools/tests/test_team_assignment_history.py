import copy
import os
import sys
from io import BytesIO
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, patch

import openpyxl

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'monitor'))
sys.path.insert(0, str(ROOT))
from services import team_assignment_history as history
with patch('google.cloud.firestore.Client'):
    from services import team_orange_review as review
    from produtividade.services import producao_import_service as importer


class AssignmentHistoryTests(TestCase):
    def setUp(self):
        self.old = {'city': 'Cidade A', 'contract': '111', 'electricians': []}

    def build(self, changes=None, previous=None, day='2026-10-01', note=''):
        return history.build_month_record(month='2026-10', effective_from=day,
            current=history.month_values(previous, '2026-10', self.old),
            changes=changes or {}, previous=previous, actor='user@example.com',
            note=note, observation={'operationalDate': '2026-11-24'})

    def test_inheritance_and_reimport_are_independent_of_current_registry(self):
        september = {**self.build(), 'monthKey': '2026-09'}
        october = self.build({'city': 'Cidade B', 'contract': '222'}, september)
        self.assertEqual(history.month_values(september, '2026-09', {})['city'], 'Cidade A')
        self.assertEqual(history.month_values(october, '2026-11', {})['city'], 'Cidade B')
        self.assertEqual(history.month_values(october, '2026-10', {'city': 'Cidade C'})['city'], 'Cidade B')

    def test_midmonth_preserves_periods_and_requires_monthly_attribution_note(self):
        with self.assertRaisesRegex(ValueError, 'atribuição'):
            self.build({'city': 'Cidade B'}, day='2026-10-15')
        record = self.build({'city': 'Cidade B'}, day='2026-10-15', note='Produção atribuída à nova base.')
        self.assertEqual([p['from'] for p in record['periods']], ['2026-10-01', '2026-10-15'])
        self.assertEqual(record['periods'][0]['values']['city'], 'Cidade A')
        self.assertEqual(record['closingValues']['city'], 'Cidade B')

    def test_backdated_period_keeps_later_period_and_next_month_closing_values(self):
        later = self.build({'city': 'Cidade C'}, day='2026-10-20', note='Mudança dia 20')
        before = copy.deepcopy(later)
        earlier = self.build({'city': 'Cidade B'}, later, day='2026-10-10', note='Correção do dia 10')
        self.assertEqual([p['from'] for p in earlier['periods']], ['2026-10-01', '2026-10-10', '2026-10-20'])
        self.assertEqual(earlier['values']['city'], 'Cidade B')
        self.assertEqual(history.month_values(earlier, '2026-11', {})['city'], 'Cidade C')
        self.assertEqual(later, before)

    def test_dates_and_required_assignment_fields(self):
        for value in ('2026-13', '2026-1', 'x'):
            with self.assertRaises(ValueError):
                history.validate_month(value)
        for value in ('2026-09-30', '2026-10-32', None):
            with self.assertRaises(ValueError):
                self.build(day=value)
        with self.assertRaisesRegex(ValueError, 'cidade/base'):
            self.build({'city': ''})


class MonthlyReviewTests(TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {'APP_SECRET_KEY': 'monthly-test'})
        self.env.start(); self.addCleanup(self.env.stop)
        self.ref, self.audit, self.month_ref, self.db, self.tx = Mock(), Mock(), Mock(), Mock(), Mock()
        self.db.collection.return_value.document.return_value = self.ref
        self.ref.collection.side_effect = lambda name: Mock(document=Mock(return_value=self.audit if name == 'assignment_decisions' else self.month_ref))
        self.audit.get.return_value.exists = False
        self.ref.get.return_value.exists = True
        self.ref.get.return_value.id = 'E1'
        self.ref.get.return_value.update_time.isoformat.return_value = 'v1'
        self.ref.get.return_value.to_dict.return_value = {'city': 'Atual', 'contract': '222', 'members': ['Nome']}
        self.signed = {'id': 'r1', 'teamKey': 'E1', 'empresa': 'ChicoEletro', 'monthKey': '2026-10',
                       'version': 'v1', 'monthVersion': history.record_version(None), 'observation': {'monthKey': '2026-10'},
                       'importContext': {'monthKey': '2026-10', 'fileName': 'outubro.xlsx', 'fileDigest': 'test'}}
        self.db.transaction.return_value = self.tx

    def save(self, *, previous=None, newest=None, changes=None, decision='confirmed', note=''):
        token = review._signer().dumps(self.signed)
        with patch.object(review, 'db', self.db), patch.object(review, 'latest_month', side_effect=[previous, newest]), \
             patch.object(review.firestore, 'transactional', side_effect=lambda f: f), patch.object(review, 'clear_teams_cache'):
            return review.save_review(token, changes or {}, 'user@example.com', effective_from='2026-10-01', decision=decision, note=note)

    def test_confirm_without_changes_and_backdated_month_does_not_rollback_registry(self):
        self.save(newest={'monthKey': '2026-11'}, changes={'city': 'Histórica', 'contract': '111'})
        writes = self.tx.set.call_args_list
        monthly = next(c.args[1] for c in writes if c.args[0] is self.month_ref)
        registry = next(c.args[1] for c in writes if c.args[0] is self.ref)
        self.assertEqual(monthly['values']['city'], 'Histórica')
        self.assertNotIn('city', registry)
        self.assertEqual(writes[-1].args[1]['actorEmail'], 'user@example.com')

    def test_confirm_unchanged_month_is_a_persistent_decision(self):
        self.assertTrue(self.save()['ok'])
        record = next(c.args[1] for c in self.tx.set.call_args_list if c.args[0] is self.month_ref)
        self.assertEqual(record['status'], 'confirmed')
        self.assertEqual(record['values']['contract'], '222')
        registry = next(c.args[1] for c in self.tx.set.call_args_list if c.args[0] is self.ref)
        self.assertNotIn('city', registry)

    def test_confirming_new_team_creates_registry_and_month_together(self):
        self.signed.update(teamKey='E3T84', version=None)
        self.ref.id = self.ref.get.return_value.id = 'E3T84'
        self.ref.get.return_value.exists = False
        self.ref.get.return_value.to_dict.return_value = None
        changes = {'city': 'Medianeira', 'contract': '4600025149',
                   'electricians': [{'fullName': 'Pessoa Teste', 'registration': '123'},
                                    {'fullName': 'Outra Pessoa', 'registration': '456'}]}
        self.assertTrue(self.save(changes=changes)['ok'])
        self.assertEqual(self.tx.create.call_args.args[1]['teamKey'], 'E3T84')
        monthly = next(c.args[1] for c in self.tx.set.call_args_list if c.args[0] is self.month_ref)
        self.assertEqual(monthly['values']['contract'], '4600025149')

    def test_month_review_saves_vehicle_metadata_in_snapshot_and_audit(self):
        changes = {'tracker': 'TRACKSOLID', 'insurance': 'OK', 'vehicleBlock': 'Ativo'}
        self.save(changes=changes)
        monthly = next(c.args[1] for c in self.tx.set.call_args_list if c.args[0] is self.month_ref)
        audit = self.tx.set.call_args_list[-1].args[1]
        for key, value in changes.items():
            self.assertEqual(monthly['values'][key], value)
            self.assertEqual(audit['after'][key], value)

    def test_pending_requires_reason_and_does_not_update_live_assignment(self):
        with self.assertRaises(ValueError):
            self.save(decision='pending')
        self.save(decision='pending', note='Aguardando confirmação da base')
        registry = next(c.args[1] for c in self.tx.set.call_args_list if c.args[0] is self.ref)
        self.assertNotIn('contract', registry)

    def test_concurrent_monthly_import_or_review_is_rejected_before_writing(self):
        with self.assertRaises(review.ReviewConflict):
            self.save(previous={'monthKey': '2026-10', 'values': {}}, newest={'monthKey': '2026-10'})
        self.tx.set.assert_not_called()

    def test_old_review_without_file_context_cannot_save_a_month(self):
        self.signed.pop('importContext')
        with self.assertRaisesRegex(review.ReviewConflict, 'arquivo de produção'):
            self.save(changes={'contract': '999'})
        self.tx.set.assert_not_called()


class MonthlyImportTests(TestCase):
    def workbook(self, extra_rows=()):
        workbook = openpyxl.Workbook()
        sheet = workbook.active
        sheet['A1'] = 'Nome do Mês é Outubro; Ano é 2026'
        for index, value in enumerate(['veiculo', 'contrato', 'Total R$', 'Dias_trab'], 1):
            sheet.cell(3, index, value)
        for index, value in enumerate(['E1', '999', 100, 2], 1):
            sheet.cell(4, index, value)
        for row in extra_rows:
            sheet.append(row)
        output = BytesIO(); workbook.save(output)
        return output.getvalue()

    def analyze(self, record, commit=False, extra_rows=(), ignored_team_keys=None):
        with patch.object(importer, 'load_teams_from_firestore', return_value={'E1': {'city': 'Hoje', 'contract': '333'}}), \
             patch.object(importer, 'latest_month', return_value=record), patch.object(importer, 'db'), \
             patch.object(importer, 'execute_import') as execute, patch.object(importer, 'get_import_job'):
            result = importer.analyze_import_file(file_name='teste.xlsx', file_bytes=self.workbook(extra_rows),
                                                   commit=commit, ignored_team_keys=ignored_team_keys)
            return result, execute

    def test_ignore_vehicle_applies_to_preview_and_execution_of_current_file(self):
        record = {'monthKey': '2026-10', 'status': 'confirmed', 'values': {'city': 'Base', 'contract': '999'}}
        rows = [['E3T84', '999', 50, 1], ['E3T84', '999', 20, 1]]
        preview, _ = self.analyze(record, extra_rows=rows)
        self.assertFalse(preview['canImport'])
        for commit in (False, True):
            result, execute = self.analyze(record, commit=commit, extra_rows=rows, ignored_team_keys=['e3t84'])
            self.assertTrue(result['canImport'])
            self.assertEqual(result['summary']['ignoredVehicleRows'], 2)
            self.assertEqual(result['summary']['ignoredTeamKeys'], ['E3T84'])
            self.assertEqual([team['teamKey'] for team in result['reviewTeams']], ['E1'])
            self.assertFalse(any('E3T84' in warning for warning in result['warningsPreview']))
            if commit:
                self.assertEqual([payload['teamKey'] for _, payload in execute.call_args.args[0]], ['E1'])
        restored, _ = self.analyze(record, extra_rows=rows)
        self.assertFalse(restored['canImport'])

    def test_preview_with_all_vehicles_ignored_cannot_import(self):
        preview, _ = self.analyze(None, ignored_team_keys=['E1'])
        self.assertFalse(preview['canImport'])
        self.assertEqual(preview['summary']['documentsToUpsert'], 0)

    def test_no_confirmed_history_blocks_import_without_writing(self):
        preview, execute = self.analyze(None)
        self.assertEqual(len(preview['reviewTeams']), 1)
        self.assertFalse(preview['canImport'])
        execute.assert_not_called()
        with self.assertRaisesRegex(ValueError, 'pendentes'):
            self.analyze(None, commit=True)

    def test_file_competence_cannot_be_overridden(self):
        with patch.object(importer, 'load_teams_from_firestore') as load:
            with self.assertRaisesRegex(ValueError, 'identificada no arquivo'):
                importer.analyze_import_file(file_name='outubro.xlsx', file_bytes=self.workbook(), selected_month_number=11)
            with self.assertRaisesRegex(ValueError, 'identificada no arquivo'):
                importer.analyze_import_file(file_name='outubro.xlsx', file_bytes=self.workbook(), selected_year=2025, commit=True)
            load.assert_not_called()

    def test_confirmed_contract_and_city_override_today_and_sheet(self):
        record = {'monthKey': '2026-10', 'status': 'confirmed', 'values': {'city': 'Histórica', 'contract': '111'}}
        preview, _ = self.analyze(record)
        self.assertTrue(preview['canImport'])
        self.assertEqual(preview['documentsPreview'][0]['cityBase'], 'Histórica')
        self.assertEqual(preview['documentsPreview'][0]['contract'], '111')

    def test_contract_warning_clears_when_month_matches_sheet(self):
        record = {'monthKey': '2026-10', 'status': 'confirmed', 'values': {'city': 'Histórica', 'contract': '111'}}
        preview, _ = self.analyze(record)
        self.assertTrue(any('diverge' in item for item in preview['warningsPreview']))
        record['values']['contract'] = '999'
        preview, _ = self.analyze(record)
        self.assertFalse(any('diverge' in item for item in preview['warningsPreview']))

    def test_legacy_plate_matches_only_its_mercosul_equivalent(self):
        self.assertEqual(importer.plate_identity('BCL-7897'), importer.plate_identity('BCL7I97'))
        self.assertNotEqual(importer.plate_identity('BCL7897'), importer.plate_identity('BCL7J97'))

    def test_inherits_closing_assignment_and_pending_cannot_be_imported(self):
        record = {'monthKey': '2026-09', 'status': 'confirmed',
                  'values': {'city': 'Antiga', 'contract': '111'},
                  'closingValues': {'city': 'Final', 'contract': '222'}}
        preview, _ = self.analyze(record)
        self.assertEqual(preview['documentsPreview'][0]['cityBase'], 'Final')
        record['status'] = 'pending'
        preview, _ = self.analyze(record)
        self.assertFalse(preview['canImport'])

    def test_import_freezes_inherited_month_and_rejects_concurrent_confirmation(self):
        source = {'monthKey': '2026-09', 'status': 'confirmed', 'values': {'city': 'A', 'contract': '111'}}
        payload = {'monthKey': '2026-10', 'teamKey': 'E1', 'assignmentTeamDocumentId': 'E1',
                   'assignmentSnapshot': {**source, 'monthKey': '2026-10'},
                   'assignmentReadVersion': history.record_version(source)}
        database, transaction = Mock(), Mock()
        database.collection.return_value.where.return_value.stream.return_value = []
        database.transaction.return_value = transaction
        with patch.object(importer, 'db', database), patch.object(importer, 'latest_month', return_value=source), \
             patch.object(importer.firestore, 'transactional', side_effect=lambda f: f):
            importer.execute_import([('E1_2026_10', payload)], {}, file_name='teste.xlsx', import_batch_id='batch')
        self.assertEqual(transaction.set.call_count, 2)
        self.assertEqual(transaction.set.call_args_list[0].args[1]['frozenByImport'], 'batch')
        transaction.reset_mock()
        with patch.object(importer, 'db', database), patch.object(importer, 'latest_month', return_value={**source, 'status': 'pending'}), \
             patch.object(importer.firestore, 'transactional', side_effect=lambda f: f):
            with self.assertRaisesRegex(ValueError, 'mudou'):
                importer.execute_import([('E1_2026_10', payload)], {}, file_name='teste.xlsx', import_batch_id='batch')
        transaction.set.assert_not_called()

    def test_changed_contract_replaces_only_old_document_for_same_team_and_month(self):
        source = {'monthKey': '2026-10', 'status': 'confirmed', 'values': {'city': 'A', 'contract': '222'}}
        payload = {'monthKey': '2026-10', 'teamKey': 'E1', 'assignmentTeamDocumentId': 'E1',
                   'assignmentSnapshot': source, 'assignmentReadVersion': history.record_version(source)}
        old, other = Mock(), Mock()
        old.id = '2026_10_111_E1'; old.to_dict.return_value = {'teamKey': 'E1'}
        other.id = '2026_10_111_E2'; other.to_dict.return_value = {'teamKey': 'E2'}
        database, transaction = Mock(), Mock()
        database.transaction.return_value = transaction
        database.collection.return_value.where.return_value.stream.return_value = [old, other]
        with patch.object(importer, 'db', database), patch.object(importer, 'latest_month', return_value=source), \
             patch.object(importer.firestore, 'transactional', side_effect=lambda f: f):
            importer.execute_import([('2026_10_222_E1', payload)], {}, file_name='teste.xlsx', import_batch_id='batch')
        transaction.delete.assert_called_once_with(old.reference)
