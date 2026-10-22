"""Vector selection human messages preserve canonical configuration and snapshot identities."""
import io
import json
from contextlib import redirect_stderr
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from kaizen_components import configuration_settings, model_availability
from kaizen_components.code_vectors import configuration as selection
from kaizen_components.denials import KaizenDenied
from kaizen_components.denial_display import render_denial
from kaizen_components.message_display import render_error
from kaizen_components.savmi import catalogue, runner


class VectorSelectionChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, 'pack_name', return_value='english'))

    def _parsed(self):
        return {'schema_version': 1, 'code_vectors': {
            'embedding_runtime': 'transformers', 'embedding_model': 'models--propietario--ñ',
            'embedding_revision': 'a' * 40, 'reranker_runtime': 'transformers',
            'reranker_model': 'models--propietario--reordenador', 'reranker_revision': 'b' * 64,
            'vector_dimensions': 4096, 'prune_retired_profiles': False,
        }}

    def _configuration(self):
        return selection.CodeVectorConfiguration(**self._parsed()['code_vectors'])

    def _deny(self, operation):
        with self.assertRaises(KaizenDenied) as caught:
            operation()
        return caught.exception

    def test_valid_selection_stays_canonical_in_both_languages(self):
        parsed = self._parsed()
        for language in ('english', 'spanish'):
            with catalogue.using_language(language), \
                    patch.object(configuration_settings, 'document', return_value=SimpleNamespace(parsed=parsed)):
                result = selection.load_code_vector_configuration()
            self.assertEqual(result.payload(), parsed['code_vectors'])

    def test_configuration_failures_localize_messages_without_rewriting_json_or_fields(self):
        cases = [
            ({}, 'configuration.toml declares nothing the code-vector lane can select from'),
            ({'schema_version': 2}, 'configuration.toml schema_version must be exactly 1'),
            ({'schema_version': 1}, 'configuration.toml must contain [code_vectors]'),
            ({'schema_version': 1, 'code_vectors': {}}, 'configuration.toml [code_vectors] must contain exactly the supported keys'),
        ]
        for field, value, expected in (
            ('vector_dimensions', True, 'must be a positive integer'),
            ('prune_retired_profiles', 1, 'must be true or false'),
            ('embedding_model', '', 'must be a nonempty string'),
            ('embedding_revision', 'A' * 40, 'must be an exact lowercase 40- or 64-hex snapshot revision'),
            ('embedding_runtime', 'unknown {ñ}', 'must select one of the runtimes llama_cpp, ollama, transformers, vllm'),
            ('embedding_model', '../fuente {ñ}', 'must be a normalized model-root-relative path'),
        ):
            parsed = self._parsed()
            parsed['code_vectors'][field] = value
            cases.append((parsed, 'configuration.toml ' + field + ' ' + expected))
        for parsed, expected in cases:
            with self.subTest(expected=expected), \
                    patch.object(configuration_settings, 'document', return_value=SimpleNamespace(parsed=parsed)):
                denied = self._deny(selection.load_code_vector_configuration)
            before = json.dumps(denied.payload(), ensure_ascii=False, sort_keys=True)
            self.assertEqual(denied.fields['message'], expected)
            with catalogue.using_language('english'):
                english = render_denial(denied)
            with catalogue.using_language('spanish'):
                spanish = render_denial(denied)
            self.assertEqual(english['message'], expected)
            self.assertNotEqual(spanish['message'], expected)
            if 'must' in expected:
                self.assertIn('debe', spanish['message'])
            else:
                self.assertIn('no declara', spanish['message'])
            self.assertEqual(json.dumps(denied.payload(), ensure_ascii=False, sort_keys=True), before)
            for field in ('field', 'selected', 'available', 'missing', 'unknown'):
                self.assertEqual(english.get(field), spanish.get(field))

    def test_runtime_denials_preserve_identity_and_opaque_path_values(self):
        cases = [
            ('ollama', None, 'the configured embedding runtime ollama serves a model over HTTP, and the embedding lane generates in process'),
            ('unknown', None, 'the configured embedding runtime is unsupported'),
            ('transformers', OSError('external {ñ}'), 'the configured embedding runtime is unavailable'),
            ('transformers', [Path('configured {ñ}'), Path('active {ñ}')], 'the code-vector lane is not running in the configured embedding runtime'),
        ]
        for runtime, resolution, expected in cases:
            with self.subTest(runtime=runtime, expected=expected), \
                    patch.object(Path, 'resolve', side_effect=resolution) as resolve:
                denied = self._deny(lambda: selection.validate_current_runtime(runtime, Path('devroot {ñ}'), 'embedding'))
            self.assertEqual(denied.fields['message'], expected)
            with catalogue.using_language('spanish'):
                shown = render_denial(denied)
            self.assertIn('embedding', shown['message'])
            self.assertNotEqual(shown['message'], expected)
            self.assertEqual(shown.get('runtime'), denied.fields.get('runtime'))
            if runtime == 'ollama':
                # This fresh action was selected when the error was created in English.
                self.assertEqual(shown['required_action'], 'select transformers as the configuration.toml [code_vectors] embedding_runtime')
                resolve.assert_not_called()

    def test_fresh_recovery_uses_selected_language_at_construction(self):
        with catalogue.using_language('spanish'):
            denied = self._deny(lambda: selection.validate_current_runtime('ollama', Path('unused'), 'reranker'))
        self.assertEqual(denied.fields['required_action'], 'seleccione transformers como reranker_runtime en [code_vectors] de configuration.toml')
        self.assertEqual(denied.fields['message'], 'the configured reranker runtime ollama serves a model over HTTP, and the reranker lane generates in process')

    def test_repeated_fstring_captures_preserve_original_format_order(self):
        events = []

        class Captured(str):
            def __format__(self, spec):
                events.append(str(self))
                return super().__format__(spec)

        denied = self._deny(lambda: selection.validate_current_runtime(Captured('ollama'), Path('unused'), Captured('embedding')))
        self.assertEqual(events, ['embedding', 'ollama', 'embedding', 'embedding'])
        with catalogue.using_language('spanish'):
            self.assertIn('embedding', render_denial(denied)['message'])
        self.assertEqual(events, ['embedding', 'ollama', 'embedding', 'embedding'])

    def test_snapshot_failure_forwards_owned_recipe_with_canonical_exception_and_payload(self):
        config = self._configuration()
        with patch.object(model_availability, 'resolve_model_asset', return_value=SimpleNamespace(path=Path('root {ñ}'))), \
                patch.object(Path, 'is_dir', return_value=False):
            denied = self._deny(lambda: config.snapshot_path('embedding'))
        cause = denied.__cause__
        expected = 'the transformers snapshot models--propietario--ñ/snapshots/' + 'a' * 40 + ' is not a directory under a declared model root'
        self.assertIs(type(cause), RuntimeError)
        self.assertEqual(cause.args, (expected,))
        self.assertEqual(denied.fields['message'], expected)
        before = denied.payload()
        with catalogue.using_language('spanish'):
            shown = render_denial(denied)
            self.assertEqual(shown['message'], render_error(cause))
            self.assertIn('la instantánea de transformers', shown['message'])
        self.assertEqual(denied.payload(), before)
        self.assertEqual(shown['model'], config.embedding_model)
        self.assertEqual(shown['revision'], config.embedding_revision)

    def test_opaque_snapshot_error_is_never_formatted_or_matched_by_text(self):
        class ExternalError(RuntimeError):
            def __format__(self, spec):
                raise AssertionError('opaque error was formatted')

        canonical = ('the transformers snapshot models--propietario--ñ/snapshots/' + 'a' * 40
                     + ' is not a directory under a declared model root')
        error = ExternalError(canonical)
        with patch.object(selection, 'transformers_snapshot', side_effect=error):
            denied = self._deny(lambda: self._configuration().snapshot_path('embedding'))
        with catalogue.using_language('spanish'):
            self.assertEqual(render_denial(denied)['message'], str(error))
        self.assertIs(denied.__cause__, error)

    def test_successful_snapshot_uses_original_exact_revision_and_path(self):
        config = self._configuration()
        path = Path('root {ñ}/snapshots/exact')
        with patch.object(selection, 'transformers_snapshot', return_value=path) as resolve:
            self.assertIs(config.snapshot_path('embedding', 'c' * 64), path)
        resolve.assert_called_once_with(config.embedding_model, 'c' * 64)

    def test_public_human_and_json_boundary_keep_distinct_representations(self):
        denied = self._deny(lambda: selection._validate_relative('../opaque {ñ}', 'embedding_model'))
        for structured in (False, True):
            stream = io.StringIO()
            with catalogue.using_language('spanish'), redirect_stderr(stream), \
                    patch.object(runner, '_resolve_service', return_value=Mock(side_effect=denied)):
                args = ['manage', 'vector', 'rebuild'] + (['--output_json'] if structured else [])
                self.assertEqual(runner.savmi_main(args), 2)
            if structured:
                self.assertEqual(json.loads(stream.getvalue()), {**denied.payload(), 'exit_code': 2})
            else:
                self.assertIn('debe ser una ruta normalizada', stream.getvalue())
                self.assertIn('embedding_model', stream.getvalue())


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.code_vectors.configuration', 'kaizen_components.model_availability'],
}
