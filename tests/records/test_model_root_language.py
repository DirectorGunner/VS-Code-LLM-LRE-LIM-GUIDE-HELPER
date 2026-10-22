"""Model-root denials localize without changing authority or asset identity."""
import io
import json
from contextlib import redirect_stderr
from pathlib import Path
import unittest
from unittest.mock import patch

from kaizen_components import language_text, model_roots as roots, paths
from kaizen_components.denials import KaizenDenied
from kaizen_components.savmi import catalogue, runner


class ModelRootLanguageChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, 'pack_name', return_value='english'))

    def denied(self, operation, *args):
        with self.assertRaises(KaizenDenied) as caught:
            operation(*args)
        self.assertEqual(caught.exception.exit_code, 2)
        return caught.exception

    def test_declaration_denials_switch_at_call_time_and_keep_exact_variables(self):
        cases = [
            (roots._declarations, {'DEVMODELS01': 'opaque'}, 'DENIED_MODEL_ROOT_NUMBERING', 'DEVMODELS01',
             'number model roots from 1 upward in plain decimal, so rename DEVMODELS01 to the next unused DEVMODELS<n>', 'numera'),
            (roots._ordered_numbers, {}, 'DENIED_MODEL_ROOT_UNDECLARED', 'DEVMODELS1',
             'set DEVMODELS1 to the directory holding local model assets; there is no built-in default', 'establece'),
            (roots._ordered_numbers, {1: 'first', 3: 'third'}, 'DENIED_MODEL_ROOT_GAP', 'DEVMODELS2',
             'set DEVMODELS2 or renumber the declarations above it so the sequence is contiguous from 1', 'establece'),
        ]
        for language in ('english', 'spanish', 'english'):
            for operation, value, code, variable, english, spanish in cases:
                with self.subTest(language=language, code=code), catalogue.using_language(language):
                    error = self.denied(operation, value)
                self.assertEqual(error.code, code)
                self.assertEqual(error.fields['variable'], variable)
                if language == 'spanish':
                    self.assertTrue(error.fields['required_action'].startswith(spanish))
                    self.assertIn(variable, error.fields['required_action'])
                else:
                    self.assertEqual(error.fields['required_action'], english)
                if code.endswith('_GAP'):
                    self.assertEqual(error.fields['declared'], ['DEVMODELS1', 'DEVMODELS3'])

    def test_physical_root_denials_preserve_path_and_never_create_it(self):
        opaque = '$DEVMODELS1/opaque {ñ}'
        for exists, code, english in (
                (False, 'DENIED_MODEL_ROOT_MISSING', 'create that directory or point DEVMODELS7 at an existing one'),
                (True, 'DENIED_MODEL_ROOT_NOT_DIRECTORY', 'point DEVMODELS7 at a directory rather than a file')):
            for language in ('english', 'spanish'):
                with self.subTest(language=language, code=code), catalogue.using_language(language), \
                        patch.object(Path, 'exists', return_value=exists), patch.object(Path, 'is_dir', return_value=False), \
                        patch.object(paths, 'shown_path', return_value=opaque), patch.object(Path, 'mkdir') as mkdir:
                    error = self.denied(roots._validated, 'DEVMODELS7', 7, str(paths.TOOL_ROOT / 'work' / 'opaque {ñ}'))
                self.assertEqual(error.code, code)
                self.assertEqual(error.fields['path'], opaque)
                self.assertEqual(error.fields['variable'], 'DEVMODELS7')
                if language == 'english':
                    self.assertEqual(error.fields['required_action'], english)
                else:
                    self.assertIn('directorio', error.fields['required_action'])
                    self.assertIn('DEVMODELS7', error.fields['required_action'])
                mkdir.assert_not_called()

    def test_asset_denials_keep_opaque_asset_and_search_order(self):
        first = roots.ModelRoot('DEVMODELS1', 1, paths.TOOL_ROOT / 'work' / 'first')
        third = roots.ModelRoot('DEVMODELS3', 3, paths.TOOL_ROOT / 'work' / 'third')
        for language in ('english', 'spanish'):
            with self.subTest(language=language), catalogue.using_language(language):
                escaped = self.denied(roots._confined, '../opaque {ñ}.gguf')
                with patch.object(roots, 'model_roots', return_value=(first, third)), patch.object(Path, 'exists', return_value=False):
                    missing = self.denied(roots.resolve_model_asset, 'opaque {ñ}.gguf')
            self.assertEqual(escaped.code, 'DENIED_MODEL_ASSET_PATH')
            self.assertEqual(escaped.fields['asset'], '../opaque {ñ}.gguf')
            self.assertEqual(missing.code, 'DENIED_MODEL_ASSET_NOT_FOUND')
            self.assertEqual(missing.fields['asset'], 'opaque {ñ}.gguf')
            self.assertEqual(missing.fields['searched'], ['DEVMODELS1', 'DEVMODELS3'])
            if language == 'english':
                self.assertEqual(escaped.fields['required_action'], 'name the asset by a path relative to a model root')
                self.assertEqual(missing.fields['required_action'], 'place the asset beneath one of the declared model roots or declare the root that holds it')
            else:
                self.assertIn('ruta relativa', escaped.fields['required_action'])
                self.assertIn('raíces', missing.fields['required_action'])

    def test_success_order_duplicates_and_child_environment_are_unchanged(self):
        first = roots.ModelRoot('DEVMODELS1', 1, paths.TOOL_ROOT / 'work' / 'first {ñ}')
        second = roots.ModelRoot('DEVMODELS2', 2, paths.TOOL_ROOT / 'work' / 'second')
        for language in ('english', 'spanish'):
            with catalogue.using_language(language), patch.object(roots, 'model_roots', return_value=(first, second)), \
                    patch.object(Path, 'exists', return_value=True):
                selected = roots.resolve_model_asset('opaque {owner}.gguf')
                base = {'PATH': 'untouched', 'HF_HOME': 'original'}
                overlay = roots.download_cache_environment(base)
            self.assertEqual(selected.root, first)
            self.assertEqual(selected.duplicates, (second,))
            self.assertEqual(selected.path, first.path / 'opaque {owner}.gguf')
            self.assertEqual(base, {'PATH': 'untouched', 'HF_HOME': 'original'})
            self.assertEqual(overlay, {'PATH': 'untouched', 'HF_HOME': str(first.path)})
            self.assertEqual(roots._ordered_numbers({2: 'second', 1: 'first'}), [1, 2])
            self.assertEqual(roots.optional_model_roots({}), ())

    def test_bootstrap_fallback_does_not_mask_denial_or_leave_guard_set(self):
        expected = 'set DEVMODELS1 to the directory holding local model assets; there is no built-in default'
        with patch.object(catalogue, 'fallback_word', side_effect=RuntimeError('opaque loader failure')):
            error = self.denied(roots._ordered_numbers, {})
        self.assertEqual(error.fields['required_action'], expected)
        self.assertFalse(language_text._BOUNDARY_ACTIVE.get())
        token = language_text._BOUNDARY_ACTIVE.set(True)
        try:
            with patch.object(catalogue, 'fallback_word') as lookup:
                error = self.denied(roots._ordered_numbers, {})
            lookup.assert_not_called()
            self.assertEqual(error.fields['required_action'], expected)
        finally:
            language_text._BOUNDARY_ACTIVE.reset(token)

    def test_public_runner_preserves_typed_envelope_in_both_output_modes(self):
        def refusal(*args):
            roots._ordered_numbers({})
        for structured in (False, True):
            output = io.StringIO()
            argv = ['scope', 'plan', 'search'] + (['--output_json'] if structured else [])
            with catalogue.using_language('spanish'), redirect_stderr(output), \
                    patch.object(runner, '_resolve_service', side_effect=refusal):
                self.assertEqual(runner.savmi_main(argv), 2)
            if structured:
                payload = json.loads(output.getvalue())
                self.assertEqual(payload['code'], 'DENIED_MODEL_ROOT_UNDECLARED')
                self.assertEqual(payload['variable'], 'DEVMODELS1')
                self.assertTrue(payload['required_action'].startswith('establece'))
            else:
                self.assertIn('establece DEVMODELS1', output.getvalue())


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.model_roots', 'kaizen_components.language_text'],
}
