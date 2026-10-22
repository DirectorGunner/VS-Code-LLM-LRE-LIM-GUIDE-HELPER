"""Transaction retry exhaustion preserves owned display and canonical diagnostic evidence."""
import io
import json
from contextlib import redirect_stderr
import unittest
from unittest.mock import Mock, patch

from kaizen_components import db_retry
from kaizen_components.denials import KaizenDenied
from kaizen_components.denial_display import render_denial
from kaizen_components.message_display import exception, render_error
from kaizen_components.savmi import catalogue, runner


class RetryDisplayChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, 'pack_name', return_value='english'))

    def _exhaust(self, error):
        events = []
        connections = []

        def connect():
            index = len(connections)
            conn = Mock()
            conn.execute.side_effect = lambda sql: events.append((index, sql))
            conn.close.side_effect = lambda: events.append((index, 'close'))
            connections.append(conn)
            return conn

        def operation(conn, attempt):
            events.append((attempt - 1, 'operation'))
            raise error

        def cleanup(conn, failure):
            self.assertIs(failure, error)
            events.append((connections.index(conn), 'cleanup'))

        with patch.object(db_retry, 'ATTEMPTS', 2), patch.object(db_retry, 'retry_delay', return_value=0), \
                patch.object(db_retry.time, 'sleep', side_effect=lambda delay: events.append(('sleep', delay))), \
                patch.object(db_retry.time, 'monotonic', side_effect=(1.0, 1.5)):
            with self.assertRaises(KaizenDenied) as caught:
                db_retry.with_retry(connect, operation, failure_cleanup=cleanup)
        self.assertEqual(events, [(0, 'BEGIN IMMEDIATE'), (0, 'operation'), (0, 'cleanup'),
            (0, 'ROLLBACK'), (0, 'close'), ('sleep', 0), (1, 'BEGIN IMMEDIATE'), (1, 'operation'),
            (1, 'cleanup'), (1, 'ROLLBACK'), (1, 'close')])
        self.assertEqual(len(connections), 2)
        return caught.exception

    def test_owned_exhaustion_projects_late_and_keeps_cause_and_error_history(self):
        error = exception(RuntimeError, 'runtime.savmi.path_errors.folder_outside', folder='snapshot {ñ}')
        denied = self._exhaust(error)
        self.assertEqual(denied.code, 'DENIED_DB_WRITE_RETRY_EXHAUSTED')
        self.assertIs(denied.__cause__, error)
        self.assertEqual(denied.fields['attempts'], 2)
        self.assertEqual(denied.fields['elapsed_ms'], 500)
        self.assertEqual(denied.fields['errors'], [str(error), str(error)])
        self.assertEqual(denied.fields['reason'], str(error))
        original = json.dumps(denied.payload(), sort_keys=True)
        for language in ('spanish', 'english'):
            with catalogue.using_language(language):
                shown = render_denial(denied)
                self.assertEqual(shown['reason'], render_error(error))
                self.assertEqual(shown['reason'].startswith('la carpeta'), language == 'spanish')
            self.assertEqual(shown['errors'], denied.fields['errors'])
            self.assertEqual(json.dumps(denied.payload(), sort_keys=True), original)

    def test_identical_opaque_error_text_does_not_acquire_language_ownership(self):
        owned = exception(RuntimeError, 'runtime.savmi.path_errors.folder_outside', folder='snapshot {ñ}')
        opaque = RuntimeError(str(owned))
        denied = self._exhaust(opaque)
        with catalogue.using_language('spanish'):
            shown = render_denial(denied)
        self.assertEqual(shown['reason'], str(opaque))
        self.assertEqual(shown['errors'], [str(opaque), str(opaque)])
        self.assertIs(denied.__cause__, opaque)

    def test_opaque_exception_format_is_not_evaluated_by_display_attachment(self):
        class OpaqueError(RuntimeError):
            def __format__(self, specification):
                raise AssertionError('opaque exception formatting must not run')

        opaque = OpaqueError('snapshot locked {ñ}')
        denied = self._exhaust(opaque)
        with catalogue.using_language('spanish'):
            shown = render_denial(denied)
        self.assertEqual(shown['reason'], 'snapshot locked {ñ}')
        self.assertEqual(shown['errors'], ['snapshot locked {ñ}', 'snapshot locked {ñ}'])
        self.assertIs(denied.__cause__, opaque)

    def test_actual_public_boundary_renders_owned_reason_and_preserves_json_envelope(self):
        denied = self._exhaust(exception(RuntimeError, 'runtime.savmi.path_errors.folder_outside', folder='snapshot {ñ}'))
        for structured in (False, True):
            stream = io.StringIO()
            with catalogue.using_language('spanish'), redirect_stderr(stream), \
                    patch.object(runner, '_resolve_service', return_value=Mock(side_effect=denied)):
                args = ['manage', 'database', 'reconcile'] + (['--output_json'] if structured else [])
                self.assertEqual(runner.savmi_main(args), denied.exit_code)
            if structured:
                self.assertEqual(json.loads(stream.getvalue()), {**denied.payload(), 'exit_code': denied.exit_code})
            else:
                self.assertIn('la carpeta', stream.getvalue())
                self.assertIn('snapshot {ñ}', stream.getvalue())

    def test_nonretryable_owned_and_typed_errors_propagate_unchanged_after_cleanup(self):
        owned = exception(RuntimeError, 'runtime.savmi.path_errors.folder_outside', folder='ordinary {ñ}')
        typed = KaizenDenied('DENIED_LOCK_FIXTURE', {'reason': 'snapshot locked'}, 2)
        for error in (owned, typed):
            conn = Mock()
            cleanup = Mock()
            connect = Mock(return_value=conn)
            with patch.object(db_retry.time, 'sleep') as sleep:
                with self.assertRaises(type(error)) as caught:
                    db_retry.with_retry(connect, Mock(side_effect=error), failure_cleanup=cleanup)
            self.assertIs(caught.exception, error)
            self.assertEqual(connect.call_count, 1)
            cleanup.assert_called_once_with(conn, error)
            self.assertEqual([call.args[0] for call in conn.execute.call_args_list], ['BEGIN IMMEDIATE', 'ROLLBACK'])
            conn.close.assert_called_once_with()
            sleep.assert_not_called()


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.db_retry'],
}
