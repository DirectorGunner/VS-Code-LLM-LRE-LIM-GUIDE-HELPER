"""Setup language presentation preserves canonical data and mocked mutation boundaries."""
import importlib
import importlib.util
import io
import json
import sys
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from kaizen_components.denial_display import attach_denial
from kaizen_components.denials import KaizenDenied
from kaizen_components.message_display import text
from kaizen_components.savmi import catalogue

ROOT = Path(__file__).resolve().parents[2]
OPAQUE = 'D:/modelos/{nombre}%!á & "quoted"'


def load_setup(name, filename):
    with patch.object(sys, 'path', [str(ROOT / 'setup'), *sys.path]):
        specification = importlib.util.spec_from_file_location(name, ROOT / 'setup' / filename)
        module = importlib.util.module_from_spec(specification)
        specification.loader.exec_module(module)
        return module


class SetupPythonLanguageChecks(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.roots = load_setup('setup_model_roots_subject', 'declare_model_roots.py')
        cls.fixtures = load_setup('setup_fixture_subject', 'provision-test-fixtures.py')
        cls.language = importlib.import_module('installer_language')

    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, 'pack_name', return_value='english'))
        self.process = self.enterContext(patch.object(self.roots.subprocess, 'run'))
        self.persist_impl = self.roots._persist
        self.persist = self.enterContext(patch.object(self.roots, '_persist'))
        self.model_roots = self.enterContext(patch.object(self.roots, 'model_roots', return_value=()))
        self.checked = self.enterContext(patch.object(self.roots, '_checked', return_value=()))
        self.names = self.enterContext(patch.object(self.roots, '_declared_names', return_value=()))
        self.provision = self.enterContext(patch.object(self.fixtures, 'provision', return_value={'status': 'OK'}))

    def call(self, function, argv):
        output, errors = io.StringIO(), io.StringIO()
        with redirect_stdout(output), redirect_stderr(errors):
            result = function(argv)
        return result, output.getvalue(), errors.getvalue()

    def exit(self, function, argv, expected):
        output, errors = io.StringIO(), io.StringIO()
        previous = catalogue._OVERRIDE.get()
        with redirect_stdout(output), redirect_stderr(errors), self.assertRaises(SystemExit) as caught:
            function(argv)
        self.assertEqual(caught.exception.code, expected)
        self.assertIs(catalogue._OVERRIDE.get(), previous)
        return output.getvalue(), errors.getvalue()

    def test_selected_help_has_real_aliases_without_running_setup(self):
        for function, flag in ((self.roots.main, '--aplicar'), (self.fixtures.main, '--comprobar')):
            output, errors = self.exit(function, ['--idioma', 'spanish', '--ayuda'], 0)
            self.assertIn('uso:', output)
            self.assertIn(flag, output)
            self.assertIn('--idioma', output)
            self.assertIn('opciones:', output)
            self.assertNotIn('show this help', output)
            self.assertEqual(errors, '')
        self.model_roots.assert_not_called()
        self.checked.assert_not_called()
        self.provision.assert_not_called()
        self.persist.assert_not_called()
        self.process.assert_not_called()

    def test_canonical_help_and_default_language_remain_admitted(self):
        output, _ = self.exit(self.roots.main, ['--help'], 0)
        self.assertIn('current declaration', output)
        self.assertIn('--apply', output)
        with patch.object(catalogue, 'pack_name', return_value='spanish'):
            catalogue.forget()
            output, _ = self.exit(self.fixtures.main, ['--help'], 0)
            self.assertIn('--comprobar', output)
        self.provision.assert_not_called()

    def test_explicit_selection_overrides_default_and_restores_outer_context(self):
        with catalogue.using_language('spanish'):
            result, output, errors = self.call(self.roots.main, ['--language-pack=english'])
            self.assertEqual(catalogue.active_language(), 'spanish')
        self.assertEqual((result, output, errors), (0, 'current declaration:\n', ''))
        self.persist.assert_not_called()

    def test_language_value_and_double_dash_argument_boundaries_are_opaque(self):
        source = ['--idioma=spanish', '--', '--language-pack', OPAQUE]
        original = list(source)
        with self.language.language_arguments(source) as remaining:
            self.assertEqual(remaining, ['--', '--language-pack', OPAQUE])
            self.assertEqual(catalogue.active_language(), 'spanish')
        self.assertEqual(source, original)
        self.assertIsNone(catalogue._OVERRIDE.get())

    def test_language_refusals_precede_all_effects_and_reset_context(self):
        for argv in (['--idioma'], ['--idioma='], ['--idioma', 'spanish', '--language-pack', 'english'],
                     ['--language-pack', '../spanish'], ['--language-pack', 'missing_setup_pack'],
                     ['--idioma', 'spanish', '--unknown'], ['--language-p', 'spanish']):
            _, errors = self.exit(self.roots.main, argv, 2)
            self.assertTrue(errors)
        self.model_roots.assert_not_called()
        self.checked.assert_not_called()
        self.persist.assert_not_called()
        self.process.assert_not_called()

    def test_unexpected_body_exception_preserves_identity_and_clears_selection(self):
        original = RuntimeError(OPAQUE)
        self.model_roots.side_effect = original
        with self.assertRaises(RuntimeError) as caught:
            self.roots.main(['--idioma', 'spanish'])
        self.assertIs(caught.exception, original)
        self.assertEqual(original.args, (OPAQUE,))
        self.assertIsNone(catalogue._OVERRIDE.get())

    def test_report_keeps_directory_values_and_does_not_persist(self):
        self.model_roots.return_value = (SimpleNamespace(variable='DEVMODELS1', path=OPAQUE),)
        result, output, _ = self.call(self.roots.main, ['--idioma', 'spanish'])
        self.assertEqual(result, 0)
        self.assertIn('declaración actual:', output)
        self.assertIn('  DEVMODELS1 = ' + OPAQUE, output)
        self.persist.assert_not_called()

    def test_omitted_apply_has_selected_remedy_and_no_write(self):
        self.checked.return_value = (SimpleNamespace(variable='DEVMODELS1', path=OPAQUE),)
        result, output, _ = self.call(self.roots.main, ['--idioma', 'spanish', OPAQUE])
        self.assertEqual(result, 0)
        self.assertIn('--aplicar', output)
        self.assertIn(OPAQUE, output)
        self.persist.assert_not_called()
        self.names.assert_not_called()
        self.process.assert_not_called()

    def test_apply_alias_and_canonical_flag_reach_identical_existing_destinations(self):
        self.names.return_value = ('DEVMODELS2',)
        for flag in ('--apply', '--aplicar'):
            self.persist.reset_mock()
            result, _, _ = self.call(self.roots.main, ['--idioma', 'spanish', flag, OPAQUE])
            self.assertEqual(result, 0)
            self.persist.assert_called_once_with({'DEVMODELS1': str(Path(OPAQUE).expanduser())}, ('DEVMODELS2',))
        self.process.assert_not_called()

    def test_owned_denials_render_without_mutating_canonical_fields_or_exception(self):
        message = text('runtime.manage.setup.current')
        denied = attach_denial(KaizenDenied('DENIED_TEST', {'required_action': message.canonical,
                                                         'path': OPAQUE}), required_action=message)
        original_fields, original_args = dict(denied.fields), denied.args
        for target, argv in ((self.model_roots, []), (self.checked, [OPAQUE])):
            target.side_effect = denied
            result, output, _ = self.call(self.roots.main, ['--idioma', 'spanish', *argv])
            self.assertEqual(result, 2)
            self.assertIn('required_action: declaración actual:', output)
            self.assertIn(OPAQUE, output)
            target.side_effect = None
        self.assertEqual(denied.fields, original_fields)
        self.assertEqual(denied.args, original_args)
        self.persist.assert_not_called()

    def test_persistence_commands_are_identical_under_mocked_windows_boundary(self):
        expected = [(['setx', 'DEVMODELS1', OPAQUE],), (['reg', 'delete', 'HKCU\\Environment', '/v', 'DEVMODELS2', '/f'],)]
        for language in ('english', 'spanish'):
            self.process.reset_mock()
            with catalogue.using_language(language), patch.object(self.roots, 'os', SimpleNamespace(name='nt')):
                with redirect_stdout(io.StringIO()) as output:
                    self.persist_impl({'DEVMODELS1': OPAQUE}, ('DEVMODELS2',))
            self.assertEqual([item.args for item in self.process.call_args_list], expected)
            for call in self.process.call_args_list:
                self.assertEqual(call.kwargs, {'check': True, 'capture_output': True, 'text': True})
            self.assertIn(OPAQUE, output.getvalue())

    def test_posix_export_statement_bytes_stay_canonical(self):
        for language in ('english', 'spanish'):
            with catalogue.using_language(language), patch.object(self.roots, 'os', SimpleNamespace(name='posix')):
                with redirect_stdout(io.StringIO()) as output:
                    self.persist_impl({'DEVMODELS1': OPAQUE}, ())
            self.assertIn('  export DEVMODELS1="' + OPAQUE + '"\n', output.getvalue())
        self.process.assert_not_called()

    def test_unowned_denial_fields_are_never_guessed_from_english_text(self):
        denied = KaizenDenied('DENIED_TEST', {'required_action': 'current declaration:', 'path': OPAQUE})
        self.model_roots.side_effect = denied
        _, output, _ = self.call(self.roots.main, ['--idioma', 'spanish'])
        self.assertIn('required_action: current declaration:', output)

    def test_fixture_json_and_sentinel_are_exact_across_languages(self):
        expected = b'# File symlink escape sentinel\n\nThis shared test file is outside repository boundaries.\n'
        self.assertEqual(self.fixtures.CONTENT, expected)
        payload = {'status': 'OK', 'outside': OPAQUE, 'link_kind': 'directory_symlink', 'created': [], 'check_only': True}
        self.provision.return_value = payload
        outputs = []
        for language, flag in (('english', '--check'), ('spanish', '--comprobar')):
            result, output, errors = self.call(self.fixtures.main, ['--language-pack', language, flag])
            self.assertEqual(result, 0)
            self.assertEqual(errors, '')
            self.provision.assert_called_with(True)
            outputs.append(output)
        self.assertEqual(outputs, [json.dumps(payload) + '\n'] * 2)

    def test_fixture_error_json_retains_exception_text_and_omitted_check_destination(self):
        original = RuntimeError('Missing fixture directory: ' + OPAQUE)
        self.provision.side_effect = original
        outputs = []
        for language in ('english', 'spanish'):
            result, output, errors = self.call(self.fixtures.main, ['--language-pack', language])
            self.assertEqual((result, output), (1, ''))
            self.provision.assert_called_with(False)
            outputs.append(errors)
        self.assertEqual(outputs, [json.dumps({'status': 'ERROR', 'error': str(original)}) + '\n'] * 2)
        self.assertEqual(original.args, ('Missing fixture directory: ' + OPAQUE,))

    def test_parser_owns_error_prose_but_keeps_canonical_stdlib_diagnostic(self):
        with catalogue.using_language('spanish'):
            parser = self.language.SetupParser(prog='setup.py')
            for argv, detail in ((['--unknown'], 'unrecognized arguments: --unknown'),
                                 (['--language-pack'], 'expected one argument')):
                _, errors = self.exit(parser.parse_args, argv, 2)
                self.assertIn('argumentos inválidos', errors)
                self.assertIn('--ayuda', errors)
                self.assertIn(detail, errors)
                self.assertIn(detail, parser.canonical_diagnostic)
                self.assertIn(parser.canonical_diagnostic, errors)

    def test_translated_alias_collision_refuses_before_parsing(self):
        with catalogue.using_language('spanish'), redirect_stderr(io.StringIO()):
            for alias in ('--ayuda', '--AYUDA'):
                parser = self.language.SetupParser()
                with self.assertRaises(SystemExit) as caught:
                    parser.public_flag('--new', alias, action='store_true')
                self.assertEqual(caught.exception.code, 2)


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['setup.declare_model_roots', 'setup.provision-test-fixtures', 'setup.installer_language'],
}
