"""Vector model failure presentation uses fake modules and retains canonical model evidence."""
from contextlib import nullcontext, redirect_stderr
import io
import json
from pathlib import Path
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import MagicMock, Mock, patch

from kaizen_components import quiet
from kaizen_components.code_vectors import embedding, model_runtime, reranker, reranker_benchmark as benchmark
from kaizen_components.denials import KaizenDenied
from kaizen_components.denial_display import render_denial
from kaizen_components.message_display import exception, render_error
from kaizen_components.savmi import catalogue, runner


class VectorRuntimeChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, 'pack_name', return_value='english'))

    def _denied(self, operation):
        with self.assertRaises(KaizenDenied) as caught:
            operation()
        return caught.exception

    def _assert_owned(self, denied, expected, spanish_fragment):
        before = denied.payload()
        self.assertEqual(denied.fields['reason'], expected)
        with catalogue.using_language('english'):
            self.assertEqual(render_denial(denied)['reason'], expected)
        with catalogue.using_language('spanish'):
            self.assertIn(spanish_fragment, render_denial(denied)['reason'])
        self.assertEqual(denied.payload(), before)

    def test_checkpoint_reason_preserves_canonical_dtype_and_formats_it_once(self):
        torch = SimpleNamespace(float16=object(), bfloat16=object(), float32=object())
        config = SimpleNamespace(quantization_config={})
        denied = self._denied(lambda: model_runtime.checkpoint_native_config(config, torch, denial_code='DENIED_FIXTURE', model='modelo {ñ}'))
        self._assert_owned(denied, 'the selected checkpoint declares quantization', 'declara cuantización')
        events = []

        class Dtype:
            def __format__(self, spec):
                events.append(spec)
                return 'opaque {ñ}'

        config = SimpleNamespace(quantization_config=None, dtype=Dtype())
        denied = self._denied(lambda: model_runtime.checkpoint_native_config(config, torch, denial_code='DENIED_FIXTURE', model='modelo {ñ}'))
        self._assert_owned(denied, 'unsupported or missing checkpoint dtype: opaque {ñ}', 'no compatible o ausente: opaque {ñ}')
        self.assertEqual(events, [''])
        self.assertEqual(denied.fields['model'], 'modelo {ñ}')

    def test_native_reason_order_and_selection_remain_exact(self):
        parameter = SimpleNamespace(is_floating_point=lambda: True, dtype='other', device=SimpleNamespace(type='cpu'))
        model = SimpleNamespace(is_quantized=True, config=SimpleNamespace(use_cache=True, _attn_implementation='other'), parameters=lambda: [parameter])
        denied = self._denied(lambda: model_runtime.validate_native_cuda_model(model, expected_dtype='native', expected_attention='selected', denial_code='DENIED_FIXTURE', model='modelo {ñ}'))
        expected = ('quantized runtime; inference cache enabled; attention implementation differs from the selected profile; '
                    'parameter dtype differs from checkpoint dtype; CPU, disk, or meta-device offload detected')
        self._assert_owned(denied, expected, 'entorno de ejecución cuantizado; caché de inferencia habilitada;')
        with catalogue.using_language('spanish'):
            self.assertTrue(render_denial(denied)['reason'].endswith('se detectó descarga a CPU, disco o dispositivo meta'))
        model.parameters = lambda: []
        denied = self._denied(lambda: model_runtime.validate_native_cuda_model(model, expected_dtype='native', denial_code='DENIED_FIXTURE', model='modelo'))
        self._assert_owned(denied, 'quantized runtime; inference cache enabled; no floating-point parameters', 'no hay parámetros de punto flotante')

    def test_attention_and_batch_guards_keep_original_exception_args(self):
        cases = [
            (lambda: model_runtime._repeat_key_value_heads(SimpleNamespace(shape=(1, 3, 2, 4)), 5), 'query heads must be divisible by key/value heads'),
            (lambda: model_runtime._cudnn_attention_forward(None, None, None, None, None, output_attentions=True), model_runtime.ATTENTION_IMPLEMENTATION + ' does not return attention weights'),
            (lambda: model_runtime.reranker_batches([1], maximum_batch_size=0), 'reranker batch controls must be positive'),
        ]
        for operation, expected in cases:
            with self.subTest(expected=expected), self.assertRaises(ValueError) as caught:
                operation()
            self.assertEqual(caught.exception.args, (expected,))
            with catalogue.using_language('spanish'):
                self.assertNotEqual(render_error(caught.exception), expected)
            self.assertEqual(caught.exception.args, (expected,))

    def test_batch_context_remedy_retains_candidate_identity(self):
        with catalogue.using_language('spanish'):
            denied = self._denied(lambda: model_runtime.reranker_batches([1, 10], context_limit=5))
        self.assertEqual(denied.fields['candidate_index'], 1)
        self.assertEqual(denied.fields['token_count'], 10)
        self.assertIn('acorte la consulta', denied.fields['required_action'])
        self.assertEqual(model_runtime.reranker_batches([2, 4, 3], maximum_batch_size=2), [[1, 2], [0]])

    def test_embedding_native_model_failure_reaches_owned_typed_reason_without_model_load(self):
        torch = ModuleType('torch')
        torch.cuda = SimpleNamespace(is_available=lambda: True)
        sentence = ModuleType('sentence_transformers')
        model = MagicMock()
        model.__getitem__ = Mock(return_value=SimpleNamespace(auto_model=None))
        sentence.SentenceTransformer = Mock(return_value=model)
        with patch.dict('sys.modules', {'torch': torch, 'sentence_transformers': sentence}), \
                patch.object(quiet, 'quiet_stderr', return_value=nullcontext()), \
                patch.object(embedding, 'register_cudnn_attention_backend'), \
                patch.object(embedding, 'model_id', return_value='modelo {ñ}'):
            denied = self._denied(lambda: embedding.QwenEmbeddingRuntime(Path('unused {ñ}')))
        self._assert_owned(denied, 'sentence-transformer did not expose its native model', 'no expuso su modelo nativo')
        self.assertEqual(denied.__cause__.args, ('sentence-transformer did not expose its native model',))
        self.assertEqual(sentence.SentenceTransformer.call_args.kwargs['local_files_only'], True)
        self.assertEqual(sentence.SentenceTransformer.call_args.kwargs['trust_remote_code'], False)

    def test_opaque_embedding_resource_error_never_acquires_ownership_or_extra_formatting(self):
        class ExternalError(RuntimeError):
            def __format__(self, spec):
                raise AssertionError('opaque exception must not be formatted')

        error = ExternalError('sentence-transformer did not expose its native model')
        runtime = object.__new__(embedding.QwenEmbeddingRuntime)
        runtime.token_count = lambda text: 1
        runtime.model = SimpleNamespace(encode=Mock(side_effect=error))
        with patch.object(embedding, 'model_id', return_value='modelo'):
            denied = self._denied(lambda: runtime.embed(['opaque {ñ}']))
        with catalogue.using_language('spanish'):
            self.assertEqual(render_denial(denied)['reason'], str(error))
        self.assertIs(denied.__cause__, error)

    def test_benchmark_errors_are_owned_without_running_gpu_operations(self):
        for counts, expected in [
            ([benchmark.MODEL_CONTEXT_LIMIT], 'reranker wrapper leaves no document-token capacity'),
            ([2, 3], 'exact-context construction produced 3 tokens, expected ' + str(benchmark.MODEL_CONTEXT_LIMIT)),
        ]:
            runtime = SimpleNamespace(token_count=Mock(side_effect=counts))
            with self.assertRaises(RuntimeError) as caught:
                benchmark._exact_context_document(runtime, 'opaque {ñ}')
            self.assertEqual(caught.exception.args, (expected,))
            with catalogue.using_language('spanish'):
                self.assertNotEqual(render_error(caught.exception), expected)
        cuda = Mock()
        for name in ('memory_allocated', 'memory_reserved', 'max_memory_allocated', 'max_memory_reserved'):
            getattr(cuda, name).return_value = 0
        runtime = SimpleNamespace(token_count=lambda query, document: 1, torch=SimpleNamespace(cuda=cuda), score=Mock(return_value=[float('nan')]))
        with patch.object(benchmark.time, 'perf_counter', side_effect=(1.0, 2.0)), self.assertRaises(RuntimeError) as caught:
            benchmark._measure(runtime, 'query', ['document'])
        self.assertEqual(caught.exception.args, ('reranker returned missing or non-finite scores',))
        with patch.object(benchmark, '_measure', side_effect=lambda *args, **kwargs: {'scores': [0.0, 1.0], 'seconds': 0.1}), self.assertRaises(RuntimeError) as caught:
            benchmark.run_reranker_hardware_benchmark(object())
        self.assertEqual(caught.exception.args, ('one or more reranker quality controls failed',))

    def test_activation_preserves_failure_code_and_closes_fake_runtime(self):
        error = exception(RuntimeError, 'runtime.manage.vector_runtime.benchmark.quality')
        runtime = Mock()
        conn = Mock()
        writes = []

        def write(operation):
            if not writes:
                writes.append('stage')
                return 4
            writes.append('failure')
            return operation(conn, 1)

        with patch.object(reranker, 'write_tx', side_effect=write), \
                patch.object(reranker, '_profile_identity', return_value=('profile', 'hash', '{}')), \
                patch.object(reranker, 'validate_model_revision', return_value='a' * 40), \
                patch.object(reranker, 'resolve_reranker_model_path', return_value=Path('unused')), \
                patch.object(reranker, 'QwenRerankerRuntime', return_value=runtime), \
                patch.object(reranker, 'run_reranker_hardware_benchmark', side_effect=error):
            denied = self._denied(lambda: reranker.activate_reranker(revision='a' * 40))
        self._assert_owned(denied, str(error), 'controles de calidad del reordenador')
        self.assertEqual(writes, ['stage', 'failure'])
        self.assertEqual(conn.execute.call_args.args[1][0], 'RERANKER_ACTIVATION_FAILED')
        runtime.close.assert_called_once_with()
        self.assertIs(denied.__cause__, error)

    def test_prompts_benchmark_inputs_and_profile_identity_are_language_independent(self):
        before = (embedding.QUERY_PROMPT, reranker.RERANK_INSTRUCTION, benchmark._QUALITY_CASES,
                  benchmark._CANDIDATE_TEMPLATES, benchmark.BENCHMARK_ID)
        with patch.object(reranker, 'model_id', return_value='publisher/model'), \
                patch.object(reranker, 'model_slug', return_value='model'):
            with catalogue.using_language('english'):
                english = reranker._profile_identity('a' * 40)
            with catalogue.using_language('spanish'):
                spanish = reranker._profile_identity('a' * 40)
                prompt = reranker.QwenRerankerRuntime._prompt('query {ñ}', 'document {ñ}')
        self.assertEqual(english, spanish)
        self.assertIn('Answer only yes or no.', prompt)
        self.assertIn('<Query>: query {ñ}', prompt)
        self.assertEqual(before, (embedding.QUERY_PROMPT, reranker.RERANK_INSTRUCTION, benchmark._QUALITY_CASES,
                                 benchmark._CANDIDATE_TEMPLATES, benchmark.BENCHMARK_ID))

    def test_public_error_boundary_localizes_human_reason_and_preserves_json(self):
        torch = SimpleNamespace(float16=object(), bfloat16=object(), float32=object())
        denied = self._denied(lambda: model_runtime.checkpoint_native_config(SimpleNamespace(quantization_config={}), torch, denial_code='DENIED_FIXTURE', model='modelo {ñ}'))
        for structured in (False, True):
            stream = io.StringIO()
            with catalogue.using_language('spanish'), redirect_stderr(stream), \
                    patch.object(runner, '_resolve_service', return_value=Mock(side_effect=denied)):
                args = ['manage', 'vector', 'activate'] + (['--output_json'] if structured else [])
                self.assertEqual(runner.savmi_main(args), 2)
            if structured:
                self.assertEqual(json.loads(stream.getvalue()), {**denied.payload(), 'exit_code': 2})
            else:
                self.assertIn('declara cuantización', stream.getvalue())


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.code_vectors.model_runtime', 'kaizen_components.code_vectors.embedding',
                 'kaizen_components.code_vectors.reranker', 'kaizen_components.code_vectors.reranker_benchmark'],
}
