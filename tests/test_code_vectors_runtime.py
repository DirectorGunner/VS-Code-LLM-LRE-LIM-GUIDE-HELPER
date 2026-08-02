"""Focused Q12 precision, context, batching, and warm-schema migration tests."""

from __future__ import annotations

import gc
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from tests._fixture_isolation import inherited_test_root

import torch

from tests._harness import kaizen
from kaizen_components.code_vectors import search as code_line_audit_search
from kaizen_components.code_vectors.embedding import QwenEmbeddingRuntime
from kaizen_components.code_vectors.model_runtime import (
    ATTENTION_IMPLEMENTATION,
    MODEL_CONTEXT_LIMIT,
    _repeat_key_value_heads,
    checkpoint_native_config,
    reranker_batches,
    validate_native_cuda_model,
)
from kaizen_components.code_vectors.profiles import DEFAULT_RERANKER_REVISION, _profile_spec
from kaizen_components.code_vectors.reranker import (
    QwenRerankerRuntime,
    _profile_identity,
)
from kaizen_components.code_vectors.reranker_benchmark import (
    BENCHMARK_ID,
    _candidate_documents,
    _exact_context_document,
)
from kaizen_components.denials import KaizenDenied


WORK_ROOT = inherited_test_root()


class _FakeTorchTypes:
    float16 = "float16"
    bfloat16 = "bfloat16"
    float32 = "float32"


class _FakeParameter:
    def __init__(self, dtype: str, device: str = "cuda") -> None:
        self.dtype = dtype
        self.device = SimpleNamespace(type=device)

    @staticmethod
    def is_floating_point() -> bool:
        return True


class ModelRuntimeGuardTest(unittest.TestCase):
    def test_grouped_key_value_heads_expand_without_value_drift(self) -> None:
        values = torch.arange(24).reshape(1, 2, 3, 4)

        expanded = _repeat_key_value_heads(values, 4)

        self.assertEqual(tuple(expanded.shape), (1, 4, 3, 4))
        self.assertTrue(torch.equal(expanded[:, 0], values[:, 0]))
        self.assertTrue(torch.equal(expanded[:, 1], values[:, 0]))
        self.assertTrue(torch.equal(expanded[:, 2], values[:, 1]))
        self.assertTrue(torch.equal(expanded[:, 3], values[:, 1]))
        with self.assertRaisesRegex(ValueError, "divisible"):
            _repeat_key_value_heads(values, 3)

    def test_checkpoint_native_config_disables_cache_and_rejects_quantization(self) -> None:
        config = SimpleNamespace(
            dtype=_FakeTorchTypes.bfloat16,
            quantization_config=None,
            use_cache=True,
        )

        dtype = checkpoint_native_config(
            config,
            _FakeTorchTypes,
            denial_code="DENIED_TEST",
            model="test",
        )

        self.assertEqual(dtype, _FakeTorchTypes.bfloat16)
        self.assertFalse(config.use_cache)
        config.quantization_config = {"bits": 8}
        with self.assertRaisesRegex(KaizenDenied, "DENIED_TEST"):
            checkpoint_native_config(
                config,
                _FakeTorchTypes,
                denial_code="DENIED_TEST",
                model="test",
            )

    def test_native_cuda_guard_rejects_dtype_drift_and_offload(self) -> None:
        config = SimpleNamespace(use_cache=False)
        valid = SimpleNamespace(
            config=config,
            is_quantized=False,
            hf_quantizer=None,
            parameters=lambda: iter([_FakeParameter(_FakeTorchTypes.bfloat16)]),
        )
        validate_native_cuda_model(
            valid,
            expected_dtype=_FakeTorchTypes.bfloat16,
            denial_code="DENIED_TEST",
            model="test",
        )
        for parameter in (
            _FakeParameter(_FakeTorchTypes.float32),
            _FakeParameter(_FakeTorchTypes.bfloat16, "cpu"),
        ):
            invalid = SimpleNamespace(
                config=config,
                is_quantized=False,
                hf_quantizer=None,
                parameters=lambda parameter=parameter: iter([parameter]),
            )
            with self.assertRaisesRegex(KaizenDenied, "DENIED_TEST"):
                validate_native_cuda_model(
                    invalid,
                    expected_dtype=_FakeTorchTypes.bfloat16,
                    denial_code="DENIED_TEST",
                    model="test",
                )
        invalid_attention = SimpleNamespace(
            config=SimpleNamespace(use_cache=False, _attn_implementation="sdpa"),
            is_quantized=False,
            hf_quantizer=None,
            parameters=lambda: iter([_FakeParameter(_FakeTorchTypes.bfloat16)]),
        )
        with self.assertRaisesRegex(KaizenDenied, "DENIED_TEST"):
            validate_native_cuda_model(
                invalid_attention,
                expected_dtype=_FakeTorchTypes.bfloat16,
                expected_attention=ATTENTION_IMPLEMENTATION,
                denial_code="DENIED_TEST",
                model="test",
            )


class _NormalizationTracker:
    def __init__(self) -> None:
        self.input_dtype = None

    def normalize(self, values: torch.Tensor, **kwargs: object) -> torch.Tensor:
        self.input_dtype = values.dtype
        return torch.nn.functional.normalize(values, **kwargs)


class _FakeEmbeddingModel:
    def __init__(self) -> None:
        self.options: dict[str, object] = {}

    def encode(self, texts: list[str], **options: object) -> torch.Tensor:
        self.options = options
        values = torch.zeros((len(texts), 4096), dtype=torch.bfloat16)
        values[:, 0] = 3
        values[:, 1] = 4
        return values


class EmbeddingFloat32BoundaryTest(unittest.TestCase):
    def test_embedding_profile_records_cudnn_full_context_and_float32_boundaries(self) -> None:
        profile = _profile_spec("line", "a" * 40)
        config = json.loads(str(profile["generator_config_json"]))

        self.assertIn("cudnn-native-f32-4096", str(profile["profile_id"]))
        self.assertEqual(config["attention_implementation"], ATTENTION_IMPLEMENTATION)
        self.assertEqual(config["max_tokens"], MODEL_CONTEXT_LIMIT)
        self.assertEqual(config["normalization_precision"], "float32")
        self.assertEqual(config["storage_precision"], "float32")

    def test_embedding_casts_before_normalization(self) -> None:
        tracker = _NormalizationTracker()
        runtime = QwenEmbeddingRuntime.__new__(QwenEmbeddingRuntime)
        runtime.model = _FakeEmbeddingModel()
        runtime.torch = SimpleNamespace(
            allclose=torch.allclose,
            float32=torch.float32,
            isfinite=torch.isfinite,
            linalg=torch.linalg,
            nn=SimpleNamespace(functional=tracker),
            ones_like=torch.ones_like,
        )

        vector = runtime.embed(["source"], batch_size=1)[0]

        self.assertEqual(tracker.input_dtype, torch.float32)
        self.assertFalse(runtime.model.options["normalize_embeddings"])
        self.assertTrue(runtime.model.options["convert_to_tensor"])
        self.assertFalse(runtime.model.options["convert_to_numpy"])
        self.assertEqual(len(vector), 4096)
        self.assertAlmostEqual(vector[0], 0.6, places=6)
        self.assertAlmostEqual(vector[1], 0.8, places=6)


class _FakeRerankerTokenizer:
    def __call__(self, inputs: str | list[str], **options: object) -> dict[str, object]:
        if isinstance(inputs, str):
            return {"input_ids": list(range(len(inputs)))}
        lengths = [len(value) for value in inputs]
        width = max(lengths, default=0)
        attention = torch.zeros((len(inputs), width), dtype=torch.long)
        for index, length in enumerate(lengths):
            attention[index, width - length:] = 1
        return {
            "input_ids": torch.zeros((len(inputs), width), dtype=torch.long),
            "attention_mask": attention,
        }


class _FakeRerankerModel:
    device = torch.device("cpu")

    def __init__(self) -> None:
        self.cache_arguments: list[bool] = []
        self.logit_windows: list[int] = []

    def __call__(self, **encoded: object) -> SimpleNamespace:
        self.cache_arguments.append(bool(encoded.pop("use_cache")))
        self.logit_windows.append(int(encoded.pop("logits_to_keep")))
        attention = encoded["attention_mask"]
        assert isinstance(attention, torch.Tensor)
        lengths = attention.sum(dim=1).to(dtype=torch.bfloat16)
        logits = torch.zeros((len(lengths), 1, 2), dtype=torch.bfloat16)
        logits[:, 0, 1] = lengths / 100
        return SimpleNamespace(logits=logits)


class _TorchScoreProxy:
    no_grad = staticmethod(torch.no_grad)

    def __init__(self) -> None:
        self.softmax_dtype = None

    def softmax(self, values: torch.Tensor, **kwargs: object) -> torch.Tensor:
        self.softmax_dtype = values.dtype
        return torch.softmax(values, **kwargs)


class RerankerContextAndBatchTest(unittest.TestCase):
    def test_pinned_revision_and_activation_benchmark_contract(self) -> None:
        self.assertRegex(DEFAULT_RERANKER_REVISION, r"^[0-9a-f]{40}$")
        self.assertEqual(len(_candidate_documents()), 256)

        runtime = SimpleNamespace(
            token_count=lambda _query, document: 79 + document.count(" x"),
        )
        document, count = _exact_context_document(runtime, "query")

        self.assertEqual(count, MODEL_CONTEXT_LIMIT)
        self.assertEqual(document.count(" x"), MODEL_CONTEXT_LIMIT - 79)

    def test_reranker_imports_torch_before_attention_registration(self) -> None:
        config = SimpleNamespace(dtype=torch.bfloat16, use_cache=True)
        tokenizer = SimpleNamespace(
            pad_token_id=None,
            eos_token_id=2,
            padding_side="right",
            convert_tokens_to_ids=lambda value: {"no": 0, "yes": 1}[value],
        )
        model = SimpleNamespace(eval=lambda: model)
        with (
            patch("torch.cuda.is_available", return_value=True),
            patch("transformers.AutoConfig.from_pretrained", return_value=config),
            patch("transformers.AutoTokenizer.from_pretrained", return_value=tokenizer),
            patch("transformers.AutoModelForCausalLM.from_pretrained", return_value=model),
            patch(
                "kaizen_components.code_vectors.reranker.register_q12_attention_backend",
                return_value=ATTENTION_IMPLEMENTATION,
            ) as register,
            patch(
                "kaizen_components.code_vectors.reranker.checkpoint_native_config",
                return_value=torch.bfloat16,
            ),
            patch("kaizen_components.code_vectors.reranker.validate_native_cuda_model"),
        ):
            runtime = QwenRerankerRuntime(Path("."))

        register.assert_called_once_with(torch)
        self.assertEqual(runtime.checkpoint_dtype, "bfloat16")
        self.assertEqual(runtime.false_id, 0)
        self.assertEqual(runtime.true_id, 1)
        self.assertEqual(runtime.tokenizer.padding_side, "left")

    def test_length_bucketed_batches_respect_padded_token_budget(self) -> None:
        self.assertEqual(
            reranker_batches([32_000, 16_000, 8_100, 8_000, 100]),
            [[0], [1, 2], [3, 4]],
        )
        with self.assertRaisesRegex(KaizenDenied, "DENIED_Q12_RERANKER_PAIR_LIMIT"):
            reranker_batches([MODEL_CONTEXT_LIMIT + 1])

    def test_reranker_uses_fp32_softmax_disables_cache_and_restores_order(self) -> None:
        runtime = QwenRerankerRuntime.__new__(QwenRerankerRuntime)
        runtime.tokenizer = _FakeRerankerTokenizer()
        runtime.model = _FakeRerankerModel()
        runtime.false_id = 0
        runtime.true_id = 1
        runtime.torch = _TorchScoreProxy()

        scores = runtime.score("query", ["a", "b" * 100, "c" * 20])

        self.assertEqual(runtime.torch.softmax_dtype, torch.float32)
        self.assertTrue(all(value is False for value in runtime.model.cache_arguments))
        self.assertEqual(runtime.model.logit_windows, [1])
        self.assertLess(scores[0], scores[2])
        self.assertLess(scores[2], scores[1])

    def test_profile_identity_records_full_context_native_compute_and_fp32_scores(self) -> None:
        profile_id, profile_hash, raw_config = _profile_identity("a" * 40)
        config = json.loads(raw_config)

        self.assertIn("cudnn-native-f32-32k", profile_id)
        self.assertEqual(len(profile_hash), 64)
        self.assertEqual(config["attention_implementation"], ATTENTION_IMPLEMENTATION)
        self.assertEqual(config["activation_benchmark"], BENCHMARK_ID)
        self.assertEqual(config["query_token_limit"], MODEL_CONTEXT_LIMIT)
        self.assertEqual(config["pair_token_limit"], MODEL_CONTEXT_LIMIT)
        self.assertEqual(config["checkpoint_precision"], "native-model-config")
        self.assertEqual(config["logits_to_keep"], 1)
        self.assertEqual(config["score_precision"], "float32")
        self.assertFalse(config["use_cache"])


class SearchContextLimitTest(unittest.TestCase):
    @staticmethod
    def _profiles() -> tuple[dict[str, object], dict[str, object]]:
        common = {
            "generator_revision": "a" * 40,
            "max_tokens": MODEL_CONTEXT_LIMIT,
        }
        return dict(common), dict(common)

    def _semantic_search(self, token_count: int) -> dict[str, object]:
        class FakeEmbedder:
            def __init__(self, _path: Path) -> None:
                pass

            @staticmethod
            def close() -> None:
                pass

            @staticmethod
            def embed(
                _texts: list[str],
                *,
                query: bool = False,
                batch_size: int = 1,
            ) -> list[list[float]]:
                return [[0.0]]

            @staticmethod
            def token_count(_text: str) -> int:
                return token_count

        with (
            patch.object(code_line_audit_search, "_active_embedding_profiles", self._profiles),
            patch.object(code_line_audit_search, "resolve_embedding_model_path", return_value=Path("model")),
            patch.object(code_line_audit_search, "QwenEmbeddingRuntime", FakeEmbedder),
            patch.object(
                code_line_audit_search,
                "_semantic_results",
                return_value={"files": [], "lines": []},
            ),
        ):
            return code_line_audit_search.search(
                devroot=Path("."),
                query="query",
                mode="semantic",
                scope="line",
            )

    def test_embedding_query_uses_profile_32k_ceiling_not_legacy_512(self) -> None:
        result = self._semantic_search(MODEL_CONTEXT_LIMIT)
        self.assertEqual(result["status"], "OK")
        with self.assertRaisesRegex(KaizenDenied, "DENIED_Q12_QUERY_TOKEN_LIMIT"):
            self._semantic_search(MODEL_CONTEXT_LIMIT + 1)


class RerankerSchemaMigrationTest(unittest.TestCase):
    def setUp(self) -> None:
        self._temporary = tempfile.TemporaryDirectory(dir=WORK_ROOT)
        self.addCleanup(self._temporary.cleanup)
        self.devroot = Path(self._temporary.name)
        self.workspace = self.devroot / "project"
        self.workspace.mkdir()
        self.environment = {"DEVROOT": str(self.devroot)}
        rc, payload = kaizen(self.workspace, "K1", env=self.environment)
        self.assertEqual(rc, 0, payload)

    def _connection(self) -> sqlite3.Connection:
        # Control database: stdlib sqlite3 only. pyturso stamps header bytes 18/19 as 255/255 and
        # stdlib then refuses the file, so pyturso must never open kaizen.db.
        return sqlite3.connect(str(self.workspace / "AI" / "db" / "kaizen.db"))

    def test_k1_rebuilds_old_defaults_without_rewriting_historical_profiles(self) -> None:
        connection = self._connection()
        try:
            for row in connection.execute(
                "PRAGMA index_list(code_vector_reranker_profiles)"
            ).fetchall():
                connection.execute(f"DROP INDEX IF EXISTS {row[1]}")
            connection.execute("DROP TABLE code_vector_reranker_profiles")
            connection.execute(
                """
                CREATE TABLE code_vector_reranker_profiles (
                    reranker_profile_key INTEGER PRIMARY KEY,
                    profile_id TEXT NOT NULL,
                    generator_id TEXT NOT NULL,
                    generator_revision TEXT NOT NULL,
                    context_policy TEXT NOT NULL,
                    generator_config_json TEXT NOT NULL,
                    profile_sha256 TEXT NOT NULL,
                    default_candidate_count INTEGER NOT NULL DEFAULT 128,
                    maximum_candidate_count INTEGER NOT NULL DEFAULT 256,
                    default_result_count INTEGER NOT NULL DEFAULT 20,
                    preceding_line_count INTEGER NOT NULL DEFAULT 8,
                    following_line_count INTEGER NOT NULL DEFAULT 8,
                    query_token_limit INTEGER NOT NULL DEFAULT 512,
                    pair_token_limit INTEGER NOT NULL DEFAULT 4096,
                    state TEXT NOT NULL,
                    failure_code TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    validated_at TEXT,
                    activated_at TEXT,
                    retired_at TEXT
                )
                """
            )
            connection.execute(
                "INSERT INTO code_vector_reranker_profiles "
                "(reranker_profile_key,profile_id,generator_id,generator_revision,context_policy,"
                "generator_config_json,profile_sha256,query_token_limit,pair_token_limit,state,"
                "created_at,updated_at) VALUES (1,'legacy','legacy','v1','legacy','{}',?,512,4096,"
                "'retired','2026-07-27T00:00:00+00:00','2026-07-27T00:00:00+00:00')",
                ("a" * 64,),
            )
            connection.commit()
        finally:
            connection.close()
        connection = None
        gc.collect()

        rc, payload = kaizen(self.workspace, "K1", env=self.environment)
        self.assertEqual(rc, 0, payload)
        connection = self._connection()
        try:
            defaults = {
                row[1]: row[4]
                for row in connection.execute(
                    "PRAGMA table_info(code_vector_reranker_profiles)"
                ).fetchall()
            }
            legacy = connection.execute(
                "SELECT profile_id,query_token_limit,pair_token_limit "
                "FROM code_vector_reranker_profiles"
            ).fetchall()
        finally:
            connection.close()

        self.assertEqual(defaults["query_token_limit"], "32768")
        self.assertEqual(defaults["pair_token_limit"], "32768")
        self.assertEqual(legacy, [("legacy", 512, 4096)])


class StatusFunnelDegradeTest(unittest.TestCase):
    """A funnel-down Q12 status answers in full, and — since task 7.2 — never asks the funnel at all.

    Before 7.2 this asserted the DEGRADE: the status action issued its one typed request, the funnel
    refused it, and the read turned that denial into a blocked ``vector-funnel-unavailable`` row.
    That request is now gone from the routine path. ARC-063 bars a status read from starting a
    stopped funnel or prolonging a running one, and the request did both — it spawns a daemon when
    none answers (``vector_store.py:119``) and stamps ``FunnelService.last_op`` when one does.

    The exact-payload assertion is kept rather than deleted, because what it was really pinning is
    unchanged and still worth pinning: the control legs survive whatever the corpus plane is doing,
    the watermark is null rather than a clean zero, and the batch is bounded to one row. Only the
    source of the corpus half moved, from the funnel to the control projection.
    """

    def test_a_shard_nobody_can_reach_yields_one_projected_row_and_no_funnel_request(self) -> None:
        from kaizen_components import vector_store
        from kaizen_components.code_vectors import status as status_module
        from kaizen_components.code_vectors import status_projection

        def _denied_funnel(corpus_id: str, op: str, args: dict | None = None):  # noqa: ANN001
            """Armed, not expected: reaching this at all is the ARC-063 violation under test."""
            raise KaizenDenied("DENIED_VECTOR_FUNNEL_UNAVAILABLE", {}, exit_code=1)

        unprojected = {"corpus_id": "code-vectors", "evaluated": False, "observed_at": None,
                       "age_seconds": None, "reason": "no-projection-row",
                       "rebuild_required": False}
        with patch.object(status_module, "read_retry",
                          return_value=([], (3, "2026-07-28T00:00:00+00:00"))), \
             patch.object(status_projection, "read", return_value=unprojected), \
             patch("kaizen_components.vector_store.request", _denied_funnel), \
             patch.object(vector_store, "_spawn_funnel",
                          side_effect=AssertionError("a status read spawned a funnel")), \
             patch("kaizen_components.vector_registry.corpus_row",
                   return_value={"corpus_id": "code-vectors", "corpus_type": "code",
                                 "shard_filename": "code-vectors.db"}), \
             patch("kaizen_components.vector_registry.shard_file",
                   return_value=SimpleNamespace(exists=lambda: True)):
            payload = status_module.status_read()

        self.assertEqual(payload["status"], "OK")
        # Nobody read the watermark, so the lag is null rather than 0: "nothing pending" would be an
        # inferred clean claim about a shard this read did not open (ARC-063).
        self.assertEqual(payload["inventory"], {
            "revision": 3,
            "updated_at": "2026-07-28T00:00:00+00:00",
            "applied_revision": None,
            "maintenance_lag": None,
        })
        # `not_evaluated`, never `idle`: the shard file exists and no build state was read.
        self.assertEqual(payload["build"], {"state": "not_evaluated", "is_building": None})
        self.assertIs(payload["observation"]["evaluated"], False, payload["observation"])
        self.assertEqual(len(payload["vector_data_warnings"]), 1, payload)
        warning = payload["vector_data_warnings"][0]
        self.assertEqual(warning["code"], status_module.PROJECTED_STATUS_CODE)
        self.assertEqual(warning["state"], "warning")
        self.assertEqual(warning["scope"], "repository")
        self.assertEqual(warning["subject"], "never observed")
        self.assertTrue(warning["checked_at"])


if __name__ == "__main__":
    unittest.main()
