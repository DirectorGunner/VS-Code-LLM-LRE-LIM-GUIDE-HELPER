"""Recovery display recipes leave validation, retained evidence and native errors canonical."""
import copy
import io
import json
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from kaizen_components.denial_display import render_denial
from kaizen_components.manage.engine_service import _engine_deny
from kaizen_components.message_display import Capture, capture, render, render_error, text
from kaizen_components.reprose_engine.controllers import harness_identity, launcher_diagnostics as diagnostics
from kaizen_components.reprose_engine.controllers import launcher_interrupted as interrupted
from kaizen_components.reprose_engine.controllers import launcher_process as processes, launcher_reconciliation as reconciliation, launcher_recovery as recovery
from kaizen_components.reprose_engine.controllers import launcher_refusal as refusal, launcher_transaction as transaction
from kaizen_components.reprose_engine.controllers import stop_control
from kaizen_components.savmi import catalogue, contract


OPAQUE = 'owner ñ {literal} --help'
LEAF = contract.LEAVES[('manage', 'engines', 'reprose')]


class RecoveryMessages(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, 'pack_name', return_value='english'))

    def translated(self, result, messages, canonical, *opaque):
        value = result[-1] if type(result) is tuple else result
        self.assertIs(type(value), str)
        self.assertEqual(value, canonical)
        message = diagnostics.selected(value, messages).message
        assert message is not None
        for language in ('spanish', 'english', 'spanish'):
            with catalogue.using_language(language):
                shown = render(message)
            self.assertEqual(shown == canonical, language == 'english')
            for item in opaque:
                self.assertIn(item, shown)
            self.assertEqual(value, canonical)
        return message

    def failure(self, kind, callback, *args, **kwargs):
        with self.assertRaises(kind) as caught:
            callback(*args, **kwargs)
        return caught.exception

    def base(self):
        return {'schema': recovery.RECOVERY_SCHEMA, 'kind': recovery.RECOVERY_KIND,
                'launch_id': 'owned', 'platform': 'windows', 'created_at': '2026-10-01T00:00:00+00:00',
                'creator': {'state': 'ok', 'pid': 9, 'creation_time_100ns': 7, 'image_path': 'python.exe'},
                'status': 'unresolved', 'controllers': []}

    def controller(self, *, windows=True):
        identity = {'state': 'ok', 'pid': 17, 'creation_time_100ns': 8, 'image_path': 'python.exe'}
        if not windows:
            identity = {'state': 'ok', 'pid': 17, 'boot_id': 'test-boot', 'start_time_ticks': 8, 'process_group': 17}
        return {'index': 1, 'pid': 17, 'birth_identity': identity,
                'process_group': None if windows else 17, 'activated': False, 'log_path': 'controller.log'}

    def test_record_and_controller_guards_preserve_types(self):
        cases = [(recovery._record_problem, ([],), {'windows': True}, 'recovery record is not an object'),
                 (recovery._record_problem, ({},), {'windows': True}, 'invalid recovery record'),
                 (recovery._validate_controllers, ([None],), {'windows': True}, 'controller evidence is malformed'),
                 (recovery._validate_controllers, ([{'index': 1, 'activated': None}],), {'windows': True},
                  'controller 1 activation state is malformed')]
        for callback, args, kwargs, canonical in cases:
            with self.subTest(canonical=canonical):
                messages = []
                result = callback(*args, **kwargs, _display=messages)
                self.translated(result, messages, canonical)
        self.assertIsNone(recovery._record_problem(self.base(), windows=True))
        self.assertEqual(recovery._validate_controllers([], windows=True), ([], None))

    def test_terminal_and_retained_validators_forward_selected_recipe(self):
        messages = []
        record = self.base()
        record['status'] = 'absence-proven'
        canonical = 'terminal proof is unavailable or has an invalid timestamp'
        result = reconciliation._retained_record_problem(Path('journal'), record, windows=True, _display=messages)
        self.translated(result, messages, canonical)
        record['proof'] = {'at': record['created_at'], 'pids': [], 'process_groups': [], 'kind': 'creator-absence'}
        messages.clear()
        self.translated(reconciliation._terminal_problem(Path('journal'), record, [], windows=True, _display=messages),
                        messages, 'creator-absence proof is malformed')

    def test_refusal_real_guard_keeps_saved_console_bytes(self):
        evidence = [{'console': OPAQUE, 'log_sha256': 'a' * 64}]
        before = copy.deepcopy(evidence)
        messages = []
        result = refusal.refusal_proof_problem(Path('controllers'), {}, evidence, _display=messages)
        self.translated(result, messages, 'startup-refusal proof inventory is invalid')
        self.assertEqual(evidence, before)
        self.assertTrue(refusal._REQUIRED_ACTION.startswith('required_action: inspect recovery_findings'))

    def test_interrupted_real_guard_and_nested_eligibility(self):
        messages = []
        canonical = 'interrupted startup campaign path is not absolute and canonical'
        self.translated(interrupted._eligible(Path('relative'), {}, _display=messages), messages, canonical)
        self.translated(interrupted.interrupted_proof_problem(Path('relative'), {}, {}, _display=messages), messages, canonical)

    def test_transaction_return_and_wait_preserve_original_error(self):
        messages = []
        canonical = 'Windows launch ownership contract is invalid'
        self.translated(transaction.contract_problem(Path('controllers'), {}, _display=messages), messages, canonical)
        self.translated(transaction.proof_problem(Path('controllers'), {}, {}, _display=messages), messages, canonical)
        raw = json.dumps({'launch_contract': 'wrong'}).encode()
        with patch.object(Path, 'open', return_value=io.BytesIO(raw)), patch.object(transaction.time, 'monotonic', return_value=0), \
                patch.object(transaction.time, 'sleep') as sleeper:
            error = self.failure(ValueError, transaction.wait_for_commit, Path('journal'), 'id', 1, 'token')
        self.assertEqual(error.args, (canonical,))
        with catalogue.using_language('spanish'):
            self.assertEqual(render_error(error), 'El contrato de propiedad del inicio de Windows no es válido')
        sleeper.assert_not_called()

    def test_wait_direct_bound_does_not_read_or_sleep_again(self):
        from kaizen_components.reprose_engine.controllers import launcher_binding
        with patch.object(Path, 'open', return_value=io.BytesIO(b'xxx')), \
                patch.object(launcher_binding, 'MAX_JOURNAL_BYTES', 1), \
                patch.object(transaction.time, 'monotonic', return_value=0), patch.object(transaction.time, 'sleep') as sleeper:
            error = self.failure(ValueError, transaction.wait_for_commit, Path('journal'), 'id', 1, 'token')
        self.assertEqual(error.args, ('launch journal exceeds its byte bound',))
        with catalogue.using_language('spanish'):
            self.assertEqual(render_error(error), 'El registro de inicio excede su límite de bytes')
        sleeper.assert_not_called()

    def test_default_group_probe_keeps_tuple_and_nested_exception(self):
        for effect, canonical in [(None, 'process group is active'),
                                  (OSError(OPAQUE), 'group absence unavailable: OSError: ' + OPAQUE)]:
            messages = []
            with patch.object(processes.os, 'killpg', create=True, side_effect=effect):
                result = processes._posix_group_absence(17, _display=messages)
            self.assertIs(type(result), tuple)
            self.assertFalse(result[0])
            self.translated(result, messages, canonical, *( [OPAQUE] if effect else []))

    def test_custom_group_callback_keeps_signature_and_text_opaque(self):
        record = self.base()
        row = self.controller(windows=False)
        record.update(platform='posix', controllers=[row])
        callback = Mock(spec=lambda group: None, return_value=(False, OPAQUE))
        messages = []
        with patch.object(reconciliation, '_receipt_terminal', return_value=None), patch.object(reconciliation, '_identity_valid', return_value=True):
            result = reconciliation._reconcile_record(Path('journal'), record, windows=False, read_table=lambda: {},
                                               capture_identity=lambda pid: {'state': 'unavailable', 'reason': 'exited'},
                                               group_absence=callback, apply=False, _display=messages)
        callback.assert_called_once_with(17)
        self.translated(result, messages, 'pid 17 process group remains or is unproven: ' + OPAQUE, OPAQUE)

    def test_source_owned_default_group_capture_reaches_outer_message(self):
        record = self.base()
        record.update(platform='posix', controllers=[self.controller(windows=False)])
        messages = []
        with patch.object(reconciliation, '_receipt_terminal', return_value=None), patch.object(reconciliation, '_identity_valid', return_value=True), \
                patch.object(processes.os, 'killpg', create=True):
            result = reconciliation._reconcile_record(Path('journal'), record, windows=False, read_table=lambda: {},
                                               capture_identity=lambda pid: {'state': 'unavailable', 'reason': 'exited'},
                                               group_absence=processes._posix_group_absence, apply=False, _display=messages)
        message = self.translated(result, messages,
                                  'pid 17 process group remains or is unproven: process group is active')
        with catalogue.using_language('spanish'):
            self.assertIn('El grupo de procesos está activo', render(message))

    def test_native_errno_subclass_args_and_opaque_function_name(self):
        for errno in (2, 5, 13, 12345):
            with self.subTest(errno=errno):
                expected = OSError(errno, f'{OPAQUE} failed with Win32 error {errno}')
                error = harness_identity._toolhelp_failure(OPAQUE, errno)
                self.assertIs(type(error), type(expected))
                self.assertEqual((error.args, error.errno, str(error)), (expected.args, expected.errno, str(expected)))
                with catalogue.using_language('spanish'):
                    shown = render_error(error)
                self.assertIn(OPAQUE + ' falló con el error de Win32 ', shown)
                self.assertEqual(error.args, expected.args)

    def test_process_table_guards_and_nested_native_error(self):
        cases = [(None, 'reader returned no table'), ({}, 'reader returned an empty table'),
                 ({1: None}, 'reader returned malformed entries'), ({0: (0, '[System Process]')}, 'reader returned no process rows')]
        for result, suffix in cases:
            error = self.failure(OSError, stop_control._validated_table, lambda: result)
            self.assertEqual(str(error), 'process table unavailable: ' + suffix)
            with catalogue.using_language('spanish'):
                self.assertNotIn('reader returned', render_error(error))
        inner = harness_identity._toolhelp_failure('ReadTable', 5)
        error = self.failure(OSError, stop_control._validated_table, Mock(side_effect=inner))
        self.assertEqual(str(error), 'process table unavailable: ' + str(inner))
        self.assertIs(error.__cause__, inner)
        with catalogue.using_language('spanish'):
            self.assertIn('ReadTable falló con el error de Win32 5', render_error(error))

    def test_aggregate_retains_findings_and_public_json(self):
        path = Path('owner ñ journal.json')
        with patch.object(Path, 'glob', return_value=[path]), patch.object(Path, 'read_text', return_value='{}'):
            error = self.failure(recovery.RecoveryAdmissionError, reconciliation.reconcile_admission, Path('controllers'),
                                 windows=True, read_table=Mock(), capture_identity=Mock(), local_pids=[3, 3], apply=False)
        canonical = ('launcher admission refused by unresolved recovery: ' + str(path)
                     + ' (pids: unknown; invalid recovery record); in-process retained ownership (pids: 3)')
        self.assertEqual(str(error), canonical)
        findings = [{'journal': str(path), 'pids': [], 'problem': 'invalid recovery record'},
                    {'journal': None, 'pids': [3], 'problem': 'in-process retained ownership'}]
        self.assertEqual(error.findings, findings)
        denied = _engine_deny(LEAF, 'DENIED_ENGINE_LAUNCH', error, error.action_message, recovery_findings=error.findings)
        original = copy.deepcopy(denied.payload())
        with catalogue.using_language('spanish'):
            shown = render_denial(denied)
            self.assertIn('registro de recuperación no válido', shown['message'])
            self.assertIn('PIDs: desconocidos', shown['message'])
            self.assertEqual(shown['recovery_findings'], findings)
        self.assertEqual(denied.payload(), original)
        self.assertEqual(error.findings, findings)

    def test_aggregate_capture_exception_is_owned_but_details_canonical(self):
        path = Path('journal.json')
        record = self.base()
        with patch.object(Path, 'glob', return_value=[path]), patch.object(Path, 'read_text', return_value=json.dumps(record)), \
                patch.object(reconciliation, '_receipt_terminal', return_value=None):
            error = self.failure(recovery.RecoveryAdmissionError, reconciliation.reconcile_admission, Path('controllers'),
                                 windows=True, read_table=Mock(), capture_identity=Mock(side_effect=OSError(OPAQUE)), apply=False)
        self.assertEqual(error.findings[0]['problem'], 'creator identity unavailable: OSError: ' + OPAQUE)
        with catalogue.using_language('spanish'):
            shown = render_error(error)
        self.assertIn('Identidad del creador no disponible: OSError: ' + OPAQUE, shown)

    def test_receipt_and_terminal_wrappers_retain_nested_validator_message(self):
        path = Path('journal.json')
        record = self.base()
        record.update(status='absence-proven')
        retained = {'schema': 'reprose-launcher-receipt/v1', 'terminal': record}
        with patch.object(Path, 'exists', return_value=True), patch.object(Path, 'read_text', return_value=json.dumps(retained)):
            error = self.failure(recovery.RecoveryAdmissionError, reconciliation._receipt_terminal, path, record)
        self.assertIn('terminal proof is unavailable', str(error))
        with catalogue.using_language('spanish'):
            self.assertIn('La prueba de finalización no está disponible', render_error(error))
        error = self.failure(recovery.RecoveryAdmissionError, reconciliation._terminalize, path, {}, 'absence-proven', {}, apply=False)
        self.assertIn('invalid recovery record', str(error))
        with catalogue.using_language('spanish'):
            self.assertIn('Registro de recuperación no válido', render_error(error))

    def test_unknown_and_edited_errors_remain_opaque(self):
        error = diagnostics.construct(ValueError, text('recovery.record.invalid'))
        error.args = (OPAQUE,)
        with catalogue.using_language('spanish'):
            self.assertEqual(render_error(error), OPAQUE)
            self.assertEqual(render_error(ValueError('invalid recovery record')), 'invalid recovery record')
        self.assertEqual(diagnostics.selected(OPAQUE, []).canonical, OPAQUE)

    def test_relay_isolates_ignored_recipes_and_keeps_none_and_tuple(self):
        destination = [text('recovery.record.invalid')]
        def opaque(*, _display=None):
            return 'invalid recovery record'
        self.assertEqual(diagnostics.relay(destination, opaque), 'invalid recovery record')
        self.assertEqual(destination, [])
        def ignored(*, _display=None):
            diagnostics.record(text('recovery.record.invalid'), _display)
            return None
        self.assertIsNone(diagnostics.relay(destination, ignored))
        self.assertEqual(destination, [])
        destination.append(text('recovery.record.invalid'))
        def different(*, _display=None):
            diagnostics.record(text('recovery.record.invalid'), _display)
            return None, OPAQUE
        result = diagnostics.relay(destination, different)
        self.assertEqual(result, (None, OPAQUE))
        self.assertEqual(destination, [])

    def test_formatted_capture_is_evaluated_once(self):
        calls = []
        class Changing(OSError):
            def __str__(self):
                calls.append('str')
                return OPAQUE if len(calls) == 1 else 'changed'
        error = self.failure(OSError, stop_control._validated_table, Mock(side_effect=Changing()))
        self.assertEqual(calls, ['str'])
        self.assertEqual(str(error), 'process table unavailable: ' + OPAQUE)
        with catalogue.using_language('spanish'):
            self.assertIn(OPAQUE, render_error(error))
        self.assertEqual(calls, ['str'])

    def test_large_join_preserves_order_and_logarithmic_depth(self):
        empty = diagnostics.joined([])
        self.assertEqual(empty, Capture(''))
        single = capture(text('recovery.record.invalid'))
        self.assertIs(diagnostics.joined([single]), single)
        values = [capture(text('recovery.identity.active', pid=str(index))) for index in range(2048)]
        joined = diagnostics.joined(values)
        self.assertEqual(joined.canonical, '; '.join(value.canonical for value in values))
        assert joined.message is not None
        with catalogue.using_language('spanish'):
            shown = render(joined.message)
        self.assertTrue(shown.startswith('El PID 0 está activo; El PID 1 está activo; '))
        self.assertTrue(shown.endswith('El PID 2047 está activo'))


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.reprose_engine.controllers.launcher_diagnostics',
                 'kaizen_components.reprose_engine.controllers.launcher_recovery',
                 'kaizen_components.reprose_engine.controllers.launcher_reconciliation',
                 'kaizen_components.reprose_engine.controllers.launcher_transaction',
                 'kaizen_components.reprose_engine.controllers.launcher_refusal',
                 'kaizen_components.reprose_engine.controllers.launcher_interrupted',
                 'kaizen_components.reprose_engine.controllers.launcher_process',
                 'kaizen_components.reprose_engine.controllers.stop_control',
                 'kaizen_components.reprose_engine.controllers.harness_identity'],
}
