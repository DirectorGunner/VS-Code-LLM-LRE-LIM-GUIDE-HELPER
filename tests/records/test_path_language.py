"""Path failures retain canonical evidence and containment while human output localizes."""
import io
import json
from contextlib import redirect_stderr
from pathlib import Path
import unittest
from unittest.mock import patch

from kaizen_components import paths
from kaizen_components.message_display import render_error
from kaizen_components.savmi import catalogue, runner


class PathLanguageChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, 'pack_name', return_value='english'))

    def stale(self):
        original = paths.TOOL_ROOT / 'work' / 'original {ñ}'
        declared = paths.TOOL_ROOT / 'work' / 'declared {owner}'
        with patch.dict(paths._SELECTED, {'KAIZEN': original}), patch.dict(paths.os.environ, {'KAIZEN': str(declared)}):
            with self.assertRaises(RuntimeError) as caught:
                paths.assert_selection_not_stale()
        return caught.exception, original, declared

    def test_stale_root_preserves_canonical_args_and_opaque_path_captures(self):
        error, original, declared = self.stale()
        expected = ('KAIZEN or DEVROOT changed after kaizen_components.paths was imported: the environment declares '
                    f'{paths.shown_path(declared.resolve())} but this process resolved {paths.shown_path(original)}. '
                    "Every write would land in the resolved data root. Set both before importing, or run through a "
                    "subprocess started in the project's folder.")
        self.assertEqual(error.args, (expected,))
        with catalogue.using_language('spanish'):
            translated = render_error(error)
        self.assertIn('cambió después de importar', translated)
        self.assertIn(paths.shown_path(original), translated)
        self.assertIn(paths.shown_path(declared.resolve()), translated)
        self.assertNotIn(str(paths.TOOL_ROOT), translated)
        self.assertEqual(str(error), expected)

    def test_an_unchanged_selection_remains_admitted_without_writes(self):
        original = paths.TOOL_ROOT.resolve()
        with patch.dict(paths._SELECTED, {'KAIZEN': original}), patch.dict(paths.os.environ, {'KAIZEN': str(original)}), \
                patch.object(Path, 'mkdir') as mkdir:
            self.assertIsNone(paths.assert_selection_not_stale())
        mkdir.assert_not_called()

    def test_folder_containment_refuses_before_creation_in_both_languages(self):
        root = paths.TOOL_ROOT / 'work' / 'permitted {ñ}'
        outside = paths.TOOL_ROOT / 'work' / 'opaque {owner}'
        canonical = 'folder is outside the project data root: ' + paths.shown_path(outside)
        for language in ('english', 'spanish', 'english'):
            with self.subTest(language=language), catalogue.using_language(language), patch.object(paths, 'DATA_ROOT', root), \
                    patch.object(Path, 'mkdir') as mkdir:
                with self.assertRaises(ValueError) as caught:
                    paths.ensure_data_folder(outside)
                self.assertEqual(str(caught.exception), canonical)
                shown = render_error(caught.exception)
                self.assertIn(paths.shown_path(outside), shown)
                self.assertEqual(shown.startswith('la carpeta'), language == 'spanish')
            mkdir.assert_not_called()

    def test_allowed_folder_result_and_creation_arguments_stay_unchanged(self):
        root = paths.TOOL_ROOT / 'work' / 'permitted {ñ}'
        child = root / 'child'
        with catalogue.using_language('spanish'), patch.object(paths, 'DATA_ROOT', root), \
                patch.object(Path, 'mkdir') as mkdir:
            self.assertEqual(paths.ensure_data_folder(child), child)
        mkdir.assert_called_once_with(parents=True, exist_ok=True)

    def test_public_runner_localizes_only_the_human_error_projection(self):
        error, _, _ = self.stale()
        for structured in (False, True):
            output = io.StringIO()
            argv = ['scope', 'plan', 'search'] + (['--output_json'] if structured else [])
            with catalogue.using_language('spanish'), redirect_stderr(output), \
                    patch.object(runner, '_resolve_service', side_effect=error):
                self.assertEqual(runner.savmi_main(argv), 1)
            if structured:
                self.assertEqual(json.loads(output.getvalue())['message'], str(error))
            else:
                self.assertIn('cambió después de importar', output.getvalue())


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.paths', 'kaizen_components.savmi.runner'],
}
