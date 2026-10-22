"""Database recovery wording preserves admission, retry and canonical diagnostic behavior."""
import io
import json
import os
import sqlite3
from contextlib import ExitStack, redirect_stderr
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from kaizen_components import paths
from kaizen_components.database_lifecycle import backup_snapshot as backup, queries_and_integrity as queries
from kaizen_components.database_lifecycle import schema_connections as connections, schema_initialize as initialization
from kaizen_components.database_lifecycle import schema_lifecycle as schema, spec_backup
from kaizen_components.db_recovery import spec_bundles
from kaizen_components.denials import KaizenDenied
from kaizen_components.denial_display import render_denial
from kaizen_components.message_display import exception, render_error
from kaizen_components.savmi import catalogue, runner


class DatabaseLanguageChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, 'pack_name', return_value='english'))
        self.root = Path(os.environ['KAIZEN_TEST_FIXTURE_ROOT']) / 'database_language'
        for module in (connections, initialization, schema):
            self.enterContext(patch.object(module, 'DB_PATH', self.root / 'control.db'))
        self.enterContext(patch.object(queries, 'DB_PATH', self.root / 'control.db'))

    def denied(self, function, *args, **kwargs):
        with self.assertRaises(KaizenDenied) as caught:
            function(*args, **kwargs)
        return caught.exception

    def test_absent_read_and_write_guards_localize_commands_before_opening(self):
        for language in ('english', 'spanish'):
            with catalogue.using_language(language), patch.object(Path, 'exists', return_value=False), \
                    patch.object(connections, 'connect') as connect, patch.object(queries, 'read_retry') as read:
                write_denial = self.denied(schema.ensure_schema)
                read_denial = self.denied(queries.fetch_all, 'SELECT opaque')
                command = ' '.join(catalogue.word(key) for key in ('family.manage', 'area.database', 'verb.reconcile'))
            for denial in (write_denial, read_denial):
                self.assertEqual(denial.code, 'DENIED_DB_ABSENT')
                self.assertIn(command, denial.fields['required_action'])
                self.assertEqual(denial.fields['db_path'], paths.shown_path(self.root / 'control.db'))
                self.assertFalse(Path(denial.fields['db_path']).is_absolute())
            connect.assert_not_called()
            read.assert_not_called()

    def test_absent_schema_status_shows_the_database_path_not_absolute(self):
        with patch.object(Path, 'exists', return_value=False):
            status = schema.schema_status()
        self.assertFalse(status['exists'])
        self.assertEqual(status['db_path'], paths.shown_path(self.root / 'control.db'))
        self.assertFalse(Path(status['db_path']).is_absolute())

    def test_lineage_refusals_precede_mutating_statements(self):
        for language in ('english', 'spanish'):
            for identity, code in ((None, 'DENIED_SCHEMA_LINEAGE_UNKNOWN'), ((999, 'opaque', None), 'DENIED_SCHEMA_LINEAGE_UNSUPPORTED')):
                conn = Mock()
                with catalogue.using_language(language), patch.object(Path, 'mkdir'), \
                        patch.object(initialization, '_stored_schema_identity', return_value=identity), \
                        patch.object(initialization, '_has_user_schema_objects', return_value=True), \
                        patch.object(initialization, 'with_retry', side_effect=lambda connect, operation: operation(conn, 1)):
                    denial = self.denied(initialization.initialize)
                self.assertEqual(denial.code, code)
                conn.execute.assert_not_called()
                self.assertEqual(('base de datos' in denial.fields['required_action']), language == 'spanish')

    def test_classification_missing_and_divergent_guards_keep_observed_data(self):
        for blocking, missing, code, command in ((True, False, 'DENIED_SCHEMA_DRIFT', 'verificar base_de_datos comprobar'),
                                                 (False, True, 'DENIED_SCHEMA_STATUS', 'gestionar base_de_datos conciliar')):
            difference = SimpleNamespace(blocking=blocking, missing=missing, missing_tables=('opaque_table',),
                                         missing_views=(), missing_columns=(('opaque_table', 'opaque_column'),))
            conn = Mock()
            with catalogue.using_language('spanish'), patch.object(schema.schema_difference, 'classify', return_value=difference), \
                    patch.object(schema.schema_difference, 'conditions', return_value=[{'code': schema.schema_difference.SHAPE_DIVERGENT, 'subject': 'opaque_table'}]):
                denial = self.denied(schema._admit_write_connection, conn)
            self.assertEqual(denial.code, code)
            self.assertIn(command, denial.fields['required_action'])
            conn.execute.assert_not_called()
            if missing:
                self.assertEqual(denial.fields['missing_columns'], ['opaque_table.opaque_column'])
            else:
                self.assertEqual(denial.fields['divergent'][0]['subject'], 'opaque_table')

    def test_five_wrappers_forward_owned_errors_without_changing_canonical_reasons(self):
        owned = exception(RuntimeError, 'runtime.savmi.path_errors.folder_outside', folder='opaque snapshot {ñ}')
        for error in (owned, RuntimeError(str(owned))):
            results = []
            with patch.object(connections.sqlite3, 'connect', side_effect=error), patch.object(connections, 'is_retryable', return_value=False), \
                    patch.object(connections.time, 'sleep') as sleep:
                results += [self.denied(connections._connect_write, create=False), self.denied(connections.connect_readonly)]
                sleep.assert_not_called()
            conn = Mock()
            with patch.object(connections, 'connect_readonly', return_value=conn), patch.object(queries, 'is_retryable', return_value=False):
                results.append(self.denied(queries.read_retry, Mock(side_effect=error)))
            self.assertEqual(conn.close.call_count, 1)
            with patch.object(schema.schema_difference, 'classify', side_effect=error):
                results.append(self.denied(schema._admit_write_connection, Mock()))
            difference = SimpleNamespace(blocking=False, missing=False)
            conn = Mock()
            conn.execute.side_effect = error
            with patch.object(schema.schema_difference, 'classify', return_value=difference):
                results.append(self.denied(schema._admit_write_connection, conn))
            self.assertEqual(len(results), 5)
            for denial in results:
                self.assertEqual(denial.fields['reason'], str(error))
                with catalogue.using_language('spanish'):
                    shown = render_denial(denial)['reason']
                self.assertIn('opaque snapshot {ñ}', shown)
                self.assertEqual(shown.startswith('la carpeta'), error is owned)

    def test_owned_status_fallback_reaches_human_boundary_with_canonical_json(self):
        conn = Mock()
        conn.execute.return_value.fetchone.return_value = None
        with patch.object(schema.schema_difference, 'classify', return_value=SimpleNamespace(blocking=False, missing=False)):
            denial = self.denied(schema._admit_write_connection, conn)
        self.assertEqual(denial.fields['reason'], 'schema_version row missing or incompatible')
        for structured in (False, True):
            stream = io.StringIO()
            with catalogue.using_language('spanish'), redirect_stderr(stream), \
                    patch.object(runner, '_resolve_service', return_value=Mock(side_effect=denial)):
                args = ['manage', 'database', 'reconcile'] + (['--output_json'] if structured else [])
                self.assertEqual(runner.savmi_main(args), 2)
            if structured:
                self.assertEqual(json.loads(stream.getvalue()), {**denial.payload(), 'exit_code': denial.exit_code})
            else:
                self.assertIn('la fila de schema_version falta o es incompatible', stream.getvalue())

    def test_missing_declared_read_object_keeps_sqlite_diagnostic(self):
        difference = SimpleNamespace(missing=True, missing_tables=('opaque',), missing_views=(), missing_columns=())
        error = sqlite3.OperationalError('no such table: opaque {ñ}')
        with catalogue.using_language('spanish'), patch.object(queries.schema_difference, 'classify', return_value=difference):
            denial = self.denied(queries._missing_object_denial, Mock(), error)
        self.assertEqual(denial.fields['sqlite_error'], str(error))
        self.assertIn('kaizen.py gestionar base_de_datos conciliar', denial.fields['required_action'])

    def test_stale_epoch_fence_refuses_before_the_record_operation(self):
        for language in ('english', 'spanish'):
            conn = Mock()
            conn.execute.return_value.fetchone.return_value = ('foreign-node', 9)
            operation = Mock()
            with catalogue.using_language(language), patch.object(paths, 'assert_selection_not_stale'), \
                    patch.object(schema, '_admit_write_connection'), \
                    patch.object(queries, 'with_retry', side_effect=lambda connect, fenced: fenced(conn, 1)):
                denial = self.denied(queries.write_tx, operation, session_fence=('opaque-session', 'local-node', 8))
            self.assertEqual(denial.code, 'DENIED_STALE_FENCE')
            self.assertEqual(denial.fields['owning_node'], 'foreign-node')
            self.assertEqual(denial.fields['node_epoch'], 9)
            self.assertEqual(denial.fields['expected_node_epoch'], 8)
            self.assertEqual(denial.fields['required_action'].startswith('esta sesión'), language == 'spanish')
            operation.assert_not_called()

    def test_journal_recovery_wording_preserves_map_overrides_and_upstream_reason(self):
        upstream = sqlite3.OperationalError('opaque SQLite {ñ}')
        for state in ('held', 'unrecovered', 'none'):
            with catalogue.using_language('spanish'):
                denial = backup._snapshot_failed(self.root / 'control.db', upstream, state)
            self.assertEqual(denial.fields['reason'], str(upstream))
            self.assertEqual(denial.fields['journal_recovery'], state)
            self.assertEqual(denial.exit_code, 2)
            self.assertTrue(denial.fields['required_action'].startswith(('un diario', 'no se pudo', 'resuelve')))
        for context in (patch.object(backup, '_JOURNAL_ACTIONS', dict(backup._JOURNAL_ACTIONS)),
                        patch.dict(backup._JOURNAL_ACTIONS, {'held': 'custom operator text'})):
            with context, catalogue.using_language('spanish'):
                self.assertEqual(backup._snapshot_failed(self.root, upstream, 'held').fields['required_action'], backup._JOURNAL_ACTIONS['held'])

    def test_backup_admission_and_collision_keep_exact_attempt_bound(self):
        with catalogue.using_language('spanish'), patch.object(Path, 'exists', return_value=False), patch.object(backup, '_snapshot_once') as snapshot:
            denial = self.denied(backup.snapshot_control_db, self.root / 'absent', self.root / 'output')
        self.assertIn('gestionar base_de_datos conciliar', denial.fields['required_action'])
        snapshot.assert_not_called()
        with catalogue.using_language('spanish'), patch.object(Path, 'mkdir', side_effect=[None] + [FileExistsError()] * 1000) as mkdir, \
                patch.object(backup, 'stored_path', side_effect=str):
            denial = self.denied(backup.new_backup_dir, self.root)
        self.assertEqual(mkdir.call_count, 1001)
        self.assertEqual(denial.code, 'DENIED_DB_BACKUP_DIR_UNAVAILABLE')
        self.assertIn('gestionar base_de_datos respaldar', denial.fields['required_action'])

    def test_specification_backup_refusal_and_copy_exception_keep_cleanup_and_canonical_text(self):
        conn = Mock()
        source = self.root / 'specifications' / 'opaque' / 'body.md'
        for copied in (False, True):
            stream = Mock()
            stream.__enter__ = Mock(return_value=stream)
            stream.__exit__ = Mock(return_value=False)
            with ExitStack() as stack:
                stack.enter_context(catalogue.using_language('spanish'))
                stack.enter_context(patch.object(spec_backup, 'open_immutable', return_value=conn))
                stack.enter_context(patch.object(spec_backup, 'referenced_spec_files', return_value=[{'path': 'opaque/body.md', 'sha256': 'expected'}]))
                stack.enter_context(patch.object(spec_backup, 'located', return_value=source))
                stack.enter_context(patch.object(spec_backup, 'spec_root', return_value=self.root / 'specifications'))
                stack.enter_context(patch.object(spec_backup, 'safe_path', side_effect=lambda root, value: root / value))
                stack.enter_context(patch.object(Path, 'mkdir'))
                stack.enter_context(patch.object(Path, 'read_bytes', return_value=b'canonical bytes'))
                stack.enter_context(patch.object(Path, 'open', return_value=stream))
                stack.enter_context(patch.object(spec_backup.os, 'fsync'))
                stack.enter_context(patch.object(spec_backup, 'digest', side_effect=['expected', 'wrong'] if copied else ['wrong']))
                cleanup = stack.enter_context(patch.object(spec_bundles, 'remove_owned_tree'))
                with self.assertRaises(OSError if copied else KaizenDenied) as caught:
                    spec_backup.snapshot_spec_bundles(self.root / 'control', self.root / 'output')
                self.assertEqual(cleanup.call_count, 1)
                if copied:
                    self.assertEqual(caught.exception.args, ('specification backup copy did not verify',))
                    self.assertIn('no superó la verificación', render_error(caught.exception))
                    self.assertEqual(stream.write.call_count, 1)
                else:
                    self.assertTrue(caught.exception.fields['required_action'].startswith('restaura'))
                    stream.write.assert_not_called()
        self.assertEqual(conn.close.call_count, 2)
        with patch.object(spec_backup, 'TEXT', dict(spec_backup.TEXT)), catalogue.using_language('spanish'):
            self.assertEqual(spec_backup._restore_action(), spec_backup.TEXT['restore'])
            self.assertEqual(render_error(spec_backup._copy_error()), spec_backup.TEXT['copy'])


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.database_lifecycle.schema_lifecycle', 'kaizen_components.database_lifecycle.queries_and_integrity',
                 'kaizen_components.database_lifecycle.backup_snapshot', 'kaizen_components.database_lifecycle.spec_backup',
                 'kaizen_components.database_lifecycle.schema_connections', 'kaizen_components.database_lifecycle.schema_initialize'],
}
