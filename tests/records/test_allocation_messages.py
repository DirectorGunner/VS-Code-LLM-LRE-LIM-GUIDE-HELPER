"""Allocation failures preserve canonical ownership and selected-language wire snapshots."""
import copy
from datetime import datetime, timezone
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from kaizen_components import db, message_display as display, paths, test_data_store as store
from kaizen_components import workspace_allocation as allocation
from kaizen_components.denials import KaizenDenied
from kaizen_components.denial_display import render_denial
from kaizen_components.manage import engine_service, gui_service
from kaizen_components.reprose_engine import campaign_layout
from kaizen_components.savmi import catalogue
from kaizen_components.test_data_contract import AllocationReconciliationRequired, TestDataError
from kaizen_components.verify import finding_reports


class AllocationMessageChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, 'pack_name', return_value='english'))
        self.root = paths.WORK_ROOT
        self.leaf = SimpleNamespace(family='manage', area='engines', verb='reprose')

    def error(self, kind, operation):
        with self.assertRaises(kind) as caught:
            operation()
        return caught.exception

    def translated(self, error, canonical, spanish):
        self.assertEqual(error.args, (canonical,))
        with catalogue.using_language('english'):
            self.assertEqual(display.render_error(error), canonical)
        with catalogue.using_language('spanish'):
            self.assertIn(spanish, display.render_error(error))
        self.assertEqual(str(error), canonical)

    def test_public_subject_failures_keep_grammar_and_original_error_arguments(self):
        cases = [
            ('a' * (allocation.MAX_SUBJECT_LENGTH + 1), f'work subject must be at most {allocation.MAX_SUBJECT_LENGTH} characters', 'como máximo'),
            ('invalid', 'work subject must be 3-4 lowercase ASCII nouns joined by single underscores', '3-4 sustantivos ASCII'),
            ('con_owner_work', 'work subject must not be or contain a Windows device name', 'dispositivo de Windows'),
        ]
        for value, canonical, spanish in cases:
            error = self.error(ValueError, lambda: allocation.validate_subject(value))
            self.translated(error, canonical, spanish)
        self.assertEqual(allocation.validate_subject('owner_test_work'), 'owner_test_work')

    def test_physical_root_and_allocated_directory_labels_are_owned_without_filesystem_mutation(self):
        with patch.object(Path, 'is_dir', return_value=False):
            error = self.error(RuntimeError, lambda: allocation._validated_work_root(self.root))
        self.translated(error, f'work root must be a physical directory: {paths.shown_path(self.root)}', 'la raíz de trabajo')
        with patch.object(Path, 'is_dir', return_value=True), patch.object(allocation, '_is_reparse', return_value=False), \
                patch.object(allocation, '_same_path', return_value=False):
            redirected = self.error(RuntimeError, lambda: allocation._validated_work_root(self.root))
        self.translated(redirected, f'work root must not traverse a link or junction: {paths.shown_path(self.root)}', 'enlace ni una unión')
        stamp = datetime(2026, 10, 2, 7, 15, tzinfo=timezone.utc)
        candidate = self.root / '202610020715_owner_test_work'
        with patch.object(allocation, '_validated_work_root', return_value=self.root), \
                patch.object(Path, 'mkdir') as mkdir, patch.object(Path, 'is_dir', return_value=False):
            allocated = self.error(RuntimeError, lambda: allocation.allocate_work_directory(self.root, 'owner_test_work', now=stamp))
        mkdir.assert_called_once_with(exist_ok=False)
        self.translated(allocated, f'allocated work directory must be a physical directory: {paths.shown_path(candidate)}', 'directorio de trabajo asignado')

    def test_containment_refusals_preserve_shown_paths_and_chained_parse_failure(self):
        relative = self.error(allocation.WorkContainmentError, lambda: allocation.require_work_descendant('owner {ñ}'))
        self.translated(relative, 'write location must be an absolute path: owner {ñ}', 'ruta absoluta: owner {ñ}')
        candidate = self.root / 'not_allocated' / 'owner {ñ}'
        shown_root, shown_candidate = paths.shown_path(self.root), paths.shown_path(candidate)
        outside = self.error(allocation.WorkContainmentError, lambda: allocation.require_work_descendant(candidate))
        self.assertIsInstance(outside.__cause__, ValueError)
        self.translated(outside, f'write location is outside every allocated folder of {shown_root}: {shown_candidate}', 'carpetas asignadas')
        allocated = self.root / '202610020715_owner_test_work'
        with patch.object(Path, 'is_dir', return_value=True), patch.object(allocation.os.path, 'lexists', return_value=True), \
                patch.object(allocation, '_is_reparse', return_value=True):
            redirected = self.error(allocation.WorkContainmentError, lambda: allocation.require_work_descendant(allocated))
        self.translated(redirected, 'write location passes through a link or junction: ' + paths.shown_path(allocated), 'enlace o una unión')

    def test_bounded_collision_exhaustion_has_no_extra_filesystem_attempt(self):
        with patch.object(allocation, '_validated_work_root', return_value=self.root), \
                patch.object(allocation, 'MAX_COLLISION_MINUTES', 1), \
                patch.object(Path, 'mkdir', side_effect=FileExistsError('opaque')) as mkdir:
            error = self.error(FileExistsError, lambda: allocation.allocate_work_directory(
                self.root, 'owner_test_work', now=datetime(2026, 10, 2, 7, 15, tzinfo=timezone.utc)))
        self.assertEqual(mkdir.call_count, 2)
        self.translated(error, 'no free work-directory name remained in the bounded minute allocation window', 'intervalo acotado')

    def test_tracked_root_and_duplicate_row_errors_keep_database_contract(self):
        cases = [(['missing'], 'work_root must be an existing physical directory', 'directorio físico existente'),
                 (['materialized', 'missing'], 'the active work root must already exist', 'ya debe existir')]
        for observed, canonical, spanish in cases:
            with patch.object(store, '_allocation_path_state', side_effect=observed):
                error = self.error(TestDataError, lambda: store._validate_work_root(self.root))
            self.translated(error, canonical, spanish)
        conn = Mock()
        conn.execute.return_value.fetchall.return_value = [(), ()]
        with patch.object(store, '_validate_work_root', return_value=self.root), \
                patch.object(store, '_work_relative', return_value='work/202610020715_owner_test_work'):
            error = self.error(TestDataError, lambda: store._inspect_work_allocation(
                conn, work_root=self.root, run_id='202610020715_owner_test_work', subject='owner_test_work'))
        self.translated(error, 'multiple retained allocations identify the same run and subject', 'varias asignaciones retenidas')
        self.assertTrue(conn.execute.call_args.args[0].startswith('SELECT'))

    def test_reconciliation_keeps_state_details_and_cause_and_report_route_forwards_owned_error(self):
        observed = {'state': 'record_missing', 'path': 'owner {ñ}', 'canonical': ['unchanged']}
        original = RuntimeError('opaque write cause')
        allocated = SimpleNamespace(run_id='202610020715_owner_test_work', subject='owner_test_work', path=self.root / 'candidate')
        with patch.object(store, '_validate_work_root'), patch.object(store, '_work_relative', return_value='work/candidate'), \
                patch.object(allocation, 'allocate_work_directory', return_value=allocated), \
                patch.object(db, 'write_tx', side_effect=[None, original]), \
                patch.object(store, 'inspect_work_allocation', return_value=observed):
            error = self.error(AllocationReconciliationRequired, lambda: store.allocate_tracked_work_directory(
                work_root=self.root, subject='owner_test_work'))
        self.assertIs(error.__cause__, original)
        self.assertEqual(error.state, 'record_missing')
        self.assertEqual(error.details, observed)
        self.translated(error, 'ordinary work allocation requires reconciliation: record_missing', 'requiere conciliación: record_missing')
        before = json.dumps(error.details, sort_keys=True)
        with patch.object(finding_reports, 'threshold', return_value=1), \
                patch.object(finding_reports, 'operation_task_dir', side_effect=error), patch.object(Path, 'write_bytes') as write:
            forwarded = self.error(AllocationReconciliationRequired, lambda: finding_reports.bounded(
                {'findings': []}, subject='contract_lint_findings', keys=('findings',), forced=True))
        self.assertIs(forwarded, error)
        self.assertEqual(json.dumps(error.details, sort_keys=True), before)
        write.assert_not_called()

    def test_zero_threshold_reports_one_finding_and_keeps_a_clean_answer_inline(self):
        from kaizen_components import configuration_settings

        values = {**configuration_settings.snapshot(), finding_reports.THRESHOLD_KEY: 0}
        with patch.object(configuration_settings, 'snapshot', return_value=values), \
                patch.object(finding_reports, 'write_report', return_value='work/202610081936_lint/findings.json') as write:
            clean = finding_reports.bounded({'status': 'OK', 'findings': []}, subject='lint', keys=('findings',), forced=False)
            reported = finding_reports.bounded({'status': 'OK', 'findings': [{'line': 3}]}, subject='lint',
                                               keys=('findings',), forced=False)
        self.assertEqual(clean, {'status': 'OK', 'findings': []})
        self.assertEqual(reported, {'status': 'OK', 'reported': 1, 'threshold': 0,
                                    'report': 'work/202610081936_lint/findings.json'})
        write.assert_called_once_with('lint', {'status': 'OK', 'findings': [{'line': 3}]})
        for invalid in (-1, True, '0'):
            with patch.object(configuration_settings, 'snapshot',
                              return_value={**values, finding_reports.THRESHOLD_KEY: invalid}):
                denied = self.error(KaizenDenied, finding_reports.threshold)
            self.assertEqual(denied.code, 'DENIED_SETTING_UNUSABLE')
            self.assertEqual(denied.fields['required_action'],
                             'declare a non-negative integer `cli.audit_report_finding_threshold` in configuration.toml')

    def test_engine_wrapper_preserves_existing_selected_language_json_and_nested_human_translation(self):
        for language in ('english', 'spanish'):
            with catalogue.using_language(language):
                error = self.error(ValueError, lambda: allocation.validate_subject('invalid'))
                expected = {
                    'english': "campaign name refused: 'invalid': work subject must be 3-4 lowercase ASCII nouns joined by single underscores",
                    'spanish': "nombre de campaña rechazado: 'invalid': work subject must be 3-4 lowercase ASCII nouns joined by single underscores",
                }[language]
                with patch.object(allocation, 'validate_subject', side_effect=error):
                    denied = self.error(KaizenDenied, lambda: engine_service._engine_name(self.leaf, 'invalid', '--create_campaign'))
                snapshot = copy.deepcopy(denied.payload())
                self.assertEqual(snapshot['message'], expected)
                projected = render_denial(denied)['message']
                self.assertIn('3-4 sustantivos ASCII' if language == 'spanish' else '3-4 lowercase ASCII nouns', projected)
                self.assertEqual(denied.payload(), snapshot)

    def test_engine_wrapper_formats_custom_repr_then_exception_exactly_once_and_keeps_opaque_text(self):
        for language, prefix in [('english', 'campaign name refused'), ('spanish', 'nombre de campaña rechazado')]:
            calls = []

            class Name(str):
                def __repr__(self):
                    calls.append('name')
                    return '<name {ñ}>'

            class Error(ValueError):
                def __format__(self, spec):
                    calls.append(('error', spec))
                    return 'work subject must be 3-4 lowercase ASCII nouns joined by single underscores'

            opaque = Error('a different str value')
            with catalogue.using_language(language), patch.object(allocation, 'validate_subject', side_effect=opaque):
                denied = self.error(KaizenDenied, lambda: engine_service._engine_name(self.leaf, Name('invalid'), '--create_campaign'))
                expected = prefix + ': <name {ñ}>: work subject must be 3-4 lowercase ASCII nouns joined by single underscores'
                self.assertEqual(denied.fields['message'], expected)
                self.assertEqual(render_denial(denied)['message'], expected)
            self.assertEqual(calls, ['name', ('error', '')])

    def test_gui_containment_wrapper_preserves_json_and_stops_before_launch_for_owned_and_opaque_errors(self):
        owned = self.error(allocation.WorkContainmentError, lambda: allocation.require_work_descendant('owner {ñ}'))
        for error, owned_display in [(owned, True), (allocation.WorkContainmentError(str(owned)), False)]:
            with patch.object(gui_service, '_interpreter', return_value='private-python'), \
                    patch.object(paths, 'resolve_declared_path', return_value=self.root), \
                    patch.object(campaign_layout, 'work_folder', return_value=self.root), \
                    patch.object(campaign_layout, 'require_work_folder', side_effect=error), \
                    patch.object(gui_service, '_spawn') as spawn, patch.object(gui_service, '_log_path') as log:
                denied = self.error(KaizenDenied, lambda: gui_service._gui(
                    SimpleNamespace(family='manage', area='gui', verb='monitor'), 'monitor',
                    {'--reprose': True, '--campaign-root': 'owner {ñ}'}))
            before = copy.deepcopy(denied.payload())
            self.assertEqual(before['message'], str(error))
            with catalogue.using_language('spanish'):
                rendered = render_denial(denied)['message']
                self.assertEqual(rendered, 'la ubicación de escritura debe ser una ruta absoluta: owner {ñ}' if owned_display else str(error))
            self.assertEqual(denied.payload(), before)
            spawn.assert_not_called()
            log.assert_not_called()


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.workspace_allocation', 'kaizen_components.test_data_contract',
                 'kaizen_components.test_data_store', 'kaizen_components.manage.engine_service',
                 'kaizen_components.manage.gui_service'],
}
