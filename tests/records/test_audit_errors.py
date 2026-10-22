"""Audit errors localize at human boundaries without changing canonical evidence or running audits."""
from contextlib import redirect_stderr
import io
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from kaizen_components import paths
from kaizen_components.denials import KaizenDenied
from kaizen_components.denial_display import render_denial
from kaizen_components.message_display import render_error
from kaizen_components.savmi import catalogue, runner
from kaizen_components.verify.code_audit import command, settings, store, tokens
from kaizen_components.verify import code_line_audit_paths as portable
from kaizen_components.verify import code_line_audit_scan as scan
from kaizen_components.verify import code_line_audit_store as inventory


class AuditErrorChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, 'pack_name', return_value='english'))
        self.root = Path(__file__).resolve().parents[2]

    def _error(self, operation, kind=scan.AuditError):
        with self.assertRaises(kind) as caught:
            operation()
        return caught.exception

    def _display(self, error, canonical, spanish):
        self.assertEqual(error.args, (canonical,))
        with catalogue.using_language('english'):
            self.assertEqual(render_error(error), canonical)
        with catalogue.using_language('spanish'):
            self.assertIn(spanish, render_error(error))
        self.assertEqual(str(error), canonical)

    def test_workspace_and_devroot_failures_do_not_start_a_run(self):
        with patch.object(Path, 'resolve', side_effect=OSError('external')), patch.object(command, 'begin_run') as begin:
            error = self._error(command._workspace)
        self._display(error, 'source root is unavailable: ' + paths.shown_path(command.SOURCE_ROOT), 'raíz del código fuente')
        begin.assert_not_called()
        with patch.dict(command.os.environ, {'DEVROOT': ''}):
            error = self._error(lambda: command._devroot(SimpleNamespace(dev_root=None)))
        self._display(error, 'DEVROOT is undeclared', 'DEVROOT no está declarado')
        self.assertFalse(error.uses_default_action)

    def test_relocation_capture_keeps_original_str_then_repr_evaluation(self):
        calls = []

        class Spelling:
            def __str__(self):
                calls.append('str')
                return 'no-equals'

            def __repr__(self):
                calls.append('repr')
                return 'opaque {ñ}'

        error = self._error(lambda: command._relocations(SimpleNamespace(relocate=[Spelling()])))
        self.assertEqual(calls, ['str', 'repr'])
        self._display(error, 'invalid relocation opaque {ñ}; expected OLD=NEW', 'reubicación no válida opaque {ñ}')
        self.assertEqual(calls, ['str', 'repr'])

    def test_relocation_validation_preserves_paths_and_valid_mapping(self):
        cases = [
            (['../old=new'], "invalid relocation path: '../old'", 'ruta de reubicación no válida'),
            (['old=one', 'old=two'], 'conflicting relocation for old', 'reubicación incompatible'),
            (['old=new', 'other=new'], 'multiple relocations target new', 'varias reubicaciones'),
        ]
        for values, canonical, spanish in cases:
            self._display(self._error(lambda: command._relocations(SimpleNamespace(relocate=values))), canonical, spanish)
        self.assertEqual(command._relocations(SimpleNamespace(relocate=['old {ñ}=new {ñ}'])), {'old {ñ}': 'new {ñ}'})

    def test_nested_limit_reasons_preserve_configuration_keys_and_canonical_args(self):
        values = {key: (2 if 'hard_' in key else 1) for key in settings.AUDIT_SETTING_FIELDS}
        key = 'code_file.target_code_line_count'
        values[key] = -1
        error = self._error(lambda: settings.audit_limits_from_values(values, 'unchanged'))
        canonical = 'configuration.toml cannot supply the audit limits: ' + key + ' is -1, not a positive integer'
        self._display(error, canonical, key + ' tiene el valor -1')
        values[key] = 3
        error = self._error(lambda: settings.audit_limits_from_values(values, 'unchanged'))
        self._display(error, 'configuration.toml cannot supply the audit limits: target_lines must be lower than maximum_lines',
                      'target_lines debe ser menor que maximum_lines')
        opaque = settings._invalid('target_lines must be lower than maximum_lines')
        with catalogue.using_language('spanish'):
            self.assertTrue(render_error(opaque).endswith('target_lines must be lower than maximum_lines'))

    def test_single_path_public_wrapper_keeps_machine_payload_and_does_not_evaluate(self):
        target = self.root / 'missing {ñ}.py'
        with patch.object(command, '_workspace', return_value=self.root), \
                patch.object(command, '_target_paths', return_value=(target,)), \
                patch.object(command, 'load_audit_limits'), \
                patch.object(Path, 'resolve', autospec=True, side_effect=lambda path, strict=False: path), \
                patch.object(Path, 'is_dir', return_value=True), patch.object(Path, 'exists', return_value=False), \
                patch.object(scan, '_is_link', return_value=False), patch.object(command, 'evaluate_records') as evaluate:
            denied = self._error(lambda: command.limit_findings(SimpleNamespace()), KaizenDenied)
        canonical = 'audit target does not exist: ' + paths.shown_path(target)
        self.assertEqual(denied.fields['message'], canonical)
        self.assertEqual(denied.code, 'DENIED_USAGE')
        with catalogue.using_language('spanish'):
            self.assertEqual(render_denial(denied)['message'], 'el destino de la auditoría no existe: ' + paths.shown_path(target))
        evaluate.assert_not_called()
        self.assertEqual(json.loads(json.dumps(denied.payload()))['message'], canonical)

    def test_traversal_errors_preserve_upstream_str_only_without_formatting(self):
        calls = []

        class External(OSError):
            def __str__(self):
                calls.append('str')
                return 'external {ñ}'

            def __format__(self, spec):
                raise AssertionError('unexpected format')

        def walk(root, *, topdown, onerror, followlinks):
            onerror(External())
            return iter(())

        with patch.object(Path, 'resolve', autospec=True, side_effect=lambda path, strict=False: path), \
                patch.object(Path, 'is_dir', return_value=True), patch.object(Path, 'exists', return_value=True), \
                patch.object(Path, 'is_file', return_value=False), patch.object(scan, '_is_link', return_value=False), \
                patch.object(scan.os, 'walk', side_effect=walk):
            error = self._error(lambda: scan.discover_code_files(self.root))
        self._display(error, 'incomplete repository traversal: external {ñ}', 'recorrido incompleto del repositorio: external {ñ}')
        self.assertEqual(calls, ['str'])

    def test_tokenizer_size_hash_and_nested_failures_never_load_a_model(self):
        selected = tokens.AuditTokenizer()
        selected._path = self.root / 'tokenizer {ñ}.json'
        with patch.object(Path, 'read_bytes', return_value=b'x'), patch.object(tokens, 'TOKENIZER_BYTES', 2):
            error = self._error(selected._load, tokens.TokenizerUnavailable)
        self._display(error, 'fixed audit tokenizer size mismatch: expected 2, observed 1', 'tamaño del tokenizador fijo')
        with patch.object(Path, 'read_bytes', return_value=b'x'), patch.object(tokens, 'TOKENIZER_BYTES', 1):
            error = self._error(selected._load, tokens.TokenizerUnavailable)
        expected = tokens.hashlib.sha256(b'x').hexdigest()
        self._display(error, 'fixed audit tokenizer hash mismatch: expected ' + tokens.TOKENIZER_SHA256 + ', observed ' + expected,
                      'hash del tokenizador fijo')
        with patch.object(Path, 'read_text', return_value='opaque source'), patch.object(selected, '_load', side_effect=error):
            outer = self._error(lambda: selected.count_file(self.root / 'code.py'), tokens.TokenizerUnavailable)
        self.assertIs(outer.__cause__, error)
        with catalogue.using_language('spanish'):
            self.assertIn('falló para', render_error(outer))
            self.assertIn('hash del tokenizador fijo', render_error(outer))
        self.assertIn(str(error), str(outer))

    def test_tokenizer_asset_and_opaque_os_errors_preserve_causes(self):
        selected = tokens.AuditTokenizer()
        cause = KaizenDenied('DENIED_EXTERNAL', {'reason': 'opaque'}, 2)
        with patch.object(tokens, 'resolve_model_asset', side_effect=cause):
            error = self._error(lambda: selected.path, tokens.TokenizerUnavailable)
        self.assertIs(error.__cause__, cause)
        self._display(error, 'fixed audit tokenizer is unavailable: no declared model root holds ' + tokens.TOKENIZER_RELATIVE_PATH.as_posix(),
                      'ninguna raíz de modelos declarada')
        selected._path = self.root / 'tokenizer {ñ}.json'
        cause = OSError('operator text {ñ}')
        with patch.object(Path, 'read_bytes', side_effect=cause):
            error = self._error(selected._load, tokens.TokenizerUnavailable)
        self.assertIs(error.__cause__, cause)
        with catalogue.using_language('spanish'):
            self.assertTrue(render_error(error).endswith(str(cause)))

    def test_portability_preserves_canonical_kind_and_unknown_kind_text(self):
        record = SimpleNamespace(relative_file='bad?.py', filename='bad?.py', directory_path='')
        error = self._error(lambda: portable.validate_new_locations(records=(record,), old_files=[], matches={}, existing_directories=set()))
        self._display(error, "non-portable file name: 'bad?.py'", "nombre de archivo no portable: 'bad?.py'")
        record = SimpleNamespace(relative_file='bad?/good.py', filename='good.py', directory_path='bad?')
        error = self._error(lambda: portable.validate_new_locations(records=(record,), old_files=[], matches={}, existing_directories=set()))
        self._display(error, "non-portable directory name: 'bad?'", "nombre de directorio no portable: 'bad?'")
        error = self._error(lambda: portable._validate_component('?', kind='file'))
        with catalogue.using_language('spanish'):
            self.assertIn('nombre de file', render_error(error))

    def test_relocation_inventory_advises_active_payload_field_without_changing_identity(self):
        old = SimpleNamespace(file_id=1, full_path='old.py', sha256='a' * 64)
        new = SimpleNamespace(relative_file='new.py', content_sha256='b' * 64)
        error = self._error(lambda: inventory._match_files([old], (new,), {}, {}, full=True))
        canonical = 'simultaneous unmatched deletions and additions could be moved-and-edited files; list each move as "old=new" in the payload\'s relocations, or pass an empty relocations list to record them as deletions and additions'
        self._display(error, canonical, 'lista reubicaciones vacía')
        with patch.object(inventory, 'write_tx') as transaction:
            error = self._error(lambda: inventory.reconcile_inventory((new, new), full_scan=True, checked_at='unchanged'))
        self._display(error, 'audit contains a cross-platform case-folded path collision', 'colisión de rutas')
        transaction.assert_not_called()

    def test_running_row_integrity_error_preserves_fake_transaction_evidence(self):
        run = store.AuditRun('run', 'lease', 'time')
        connection = Mock()

        def execute(sql, args=()):
            value = ('run', 'lease') if 'active_run_id,lease_token' in sql else (7,) if sql.startswith('SELECT inventory_revision') else (0,)
            return SimpleNamespace(fetchone=lambda: value)

        connection.execute.side_effect = execute
        with patch.object(store, 'write_tx', side_effect=lambda operation: operation(connection, 1)):
            error = self._error(lambda: store.complete_run(run, inventory_revision=7, findings=(), token_rows=()), RuntimeError)
        self._display(error, 'audit completion did not update exactly one running row', 'exactamente una fila en ejecución')
        self.assertFalse(any('last_complete_run_id=?' in call.args[0] for call in connection.execute.call_args_list))

    def test_full_audit_keeps_incomplete_evidence_canonical_and_human_output_translated(self):
        error = self._error(lambda: command._portable_path('../opaque {ñ}'))
        run = store.AuditRun('run', 'lease', 'time')
        with patch.object(command, '_workspace', return_value=self.root), patch.object(command, '_devroot', return_value=self.root), \
                patch.object(command, '_target_paths', return_value=()), patch.object(command, 'begin_run', return_value=run), \
                patch.object(command, 'load_audit_limits', side_effect=error), patch.object(command, 'mark_incomplete') as incomplete:
            denied = self._error(lambda: command._run_audit(SimpleNamespace()), KaizenDenied)
        incomplete.assert_called_once_with(run, 'DENIED_CODE_AUDIT_INCOMPLETE', str(error))
        self.assertEqual(denied.fields['message'], str(error))
        self.assertIs(denied.__cause__, error)
        before = denied.payload()
        for structured in (False, True):
            stream = io.StringIO()
            with catalogue.using_language('spanish'), redirect_stderr(stream), \
                    patch.object(runner, '_resolve_service', return_value=Mock(side_effect=denied)):
                args = ['verify', 'audit', 'lint'] + (['--output_json'] if structured else [])
                self.assertEqual(runner.savmi_main(args), 2)
            if structured:
                self.assertEqual(json.loads(stream.getvalue()), {**before, 'exit_code': 2})
            else:
                self.assertIn('ruta de reubicación no válida', stream.getvalue())
        self.assertEqual(denied.payload(), before)

    def test_wrapper_does_not_adopt_matching_external_text_or_call_format(self):
        class External(RuntimeError):
            def __format__(self, spec):
                raise AssertionError('unexpected format')

        error = External('source root is unavailable: opaque')
        with patch.object(command, '_workspace', side_effect=error), patch.object(command, 'begin_run') as begin:
            denied = self._error(lambda: command._run_audit(SimpleNamespace()), KaizenDenied)
        with catalogue.using_language('spanish'):
            self.assertEqual(render_denial(denied)['message'], str(error))
        self.assertIs(denied.__cause__, error)
        begin.assert_not_called()

    def test_tokenizer_public_wrappers_keep_distinct_recovery_and_canonical_payloads(self):
        selected = tokens.AuditTokenizer()
        selected._path = self.root / 'tokenizer.json'
        with patch.object(Path, 'read_bytes', return_value=b'x'), patch.object(tokens, 'TOKENIZER_BYTES', 2):
            error = self._error(selected._load, tokens.TokenizerUnavailable)
        actions = []
        for operation in (command._run_audit, command.limit_findings):
            with patch.object(command, '_workspace', side_effect=error), patch.object(command, 'begin_run') as begin:
                denied = self._error(lambda: operation(SimpleNamespace()), KaizenDenied)
            self.assertEqual(denied.code, 'DENIED_CODE_AUDIT_TOKENIZER')
            self.assertEqual(denied.fields['message'], str(error))
            actions.append(denied.fields['required_action'])
            with catalogue.using_language('spanish'):
                self.assertIn('tamaño del tokenizador fijo', render_denial(denied)['message'])
            self.assertIs(denied.__cause__, error)
            begin.assert_not_called()
        self.assertNotEqual(*actions)


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.verify.code_audit.command', 'kaizen_components.verify.code_audit.settings',
                 'kaizen_components.verify.code_audit.tokens', 'kaizen_components.verify.code_audit.store',
                 'kaizen_components.verify.code_line_audit_scan', 'kaizen_components.verify.code_line_audit_paths',
                 'kaizen_components.verify.code_line_audit_store'],
}
