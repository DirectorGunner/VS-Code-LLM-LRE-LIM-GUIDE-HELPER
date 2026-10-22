"""Focused checks for runtime and model selection: every lane's runtime key admits exactly the four
runtime ids and refuses a fifth naming the field, the vector lanes refuse the served runtimes naming
transformers, the reviewer refuses transformers naming the served runtimes, each resolver answers
for its runtime with no server running, the reviewer's advisories name the selected runtime, and
the review contract hash separates runtimes."""

from __future__ import annotations

import json
import os
import shutil
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from kaizen_components import model_availability, paths
from kaizen_components import local_process_observation as processes
from kaizen_components import local_listener_observation as listeners
from kaizen_components.verify.code_audit import reviewer
from kaizen_components.verify.code_line_audit_scan import AuditError
from kaizen_components.code_vectors import configuration as vector_configuration
from kaizen_components.denials import KaizenDenied

PROMPT = (
    "Label this in {code_path_name_target_code_points} characters:\n<source>\nRespond with the label."
)
LIMITS = SimpleNamespace(target_name_code_points=24, maximum_name_code_points=64)
REVISION = "1" * 40
SERVED = model_availability.SERVED_RUNTIME_IDS
FOUR = model_availability.RUNTIME_IDS


def _document(parsed: dict) -> SimpleNamespace:
    return SimpleNamespace(raw=json.dumps(parsed, sort_keys=True).encode("utf-8"), parsed=parsed)


def _vector_parsed(embedding_runtime: str = "transformers", reranker_runtime: str = "transformers") -> dict:
    return {
        "schema_version": 1,
        "code_vectors": {
            "embedding_runtime": embedding_runtime,
            "embedding_model": "hub/models--Qwen--Qwen3-Embedding-8B",
            "embedding_revision": REVISION,
            "reranker_runtime": reranker_runtime,
            "reranker_model": "hub/models--Qwen--Qwen3-Reranker-8B",
            "reranker_revision": REVISION,
            "vector_dimensions": 4096,
            "prune_retired_profiles": False,
        },
    }


def _reviewer_parsed(**lane: object) -> dict:
    return {"schema_version": 1, "code_audit": {"filename_review": lane}}


def _review_configuration(runtime: str, model_id: str | None) -> reviewer.ReviewConfiguration:
    return reviewer.ReviewConfiguration(
        runtime=runtime,
        base_url=None,
        model_id=model_id,
        prompt_template=PROMPT,
        name_should=24,
        name_must=64,
        configuration_sha256="0" * 64,
        review_contract_sha256="1" * 64,
    )


class _Requests:
    """A stand-in for the JSON request: records every URL and answers or raises as told."""

    def __init__(self, answer: object) -> None:
        self.answer = answer
        self.urls: list[str] = []

    def __call__(self, url: str, *, payload: object, timeout: float, maximum_bytes: int | None = None) -> object:
        self.urls.append(url)
        if isinstance(self.answer, BaseException):
            raise self.answer
        return self.answer


class ModelAvailabilityChecks(unittest.TestCase):
    def setUp(self) -> None:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M")
        self.base = paths.WORK_ROOT / f"{stamp}_model_availability_run"
        shutil.rmtree(self.base, ignore_errors=True)
        self.base.mkdir(parents=True)

    def tearDown(self) -> None:
        shutil.rmtree(self.base, ignore_errors=True)

    def _load_vector(self, parsed: dict) -> vector_configuration.CodeVectorConfiguration:
        with mock.patch("kaizen_components.configuration_settings.document", return_value=_document(parsed)):
            return vector_configuration.load_code_vector_configuration()

    def _load_reviewer(self, parsed: dict) -> reviewer.ReviewConfiguration:
        with mock.patch("kaizen_components.configuration_settings.document", return_value=_document(parsed)):
            return reviewer._configuration(limits=LIMITS)

    def test_vector_lanes_admit_the_four_ids_and_refuse_a_fifth(self) -> None:
        for runtime in FOUR:
            selected = self._load_vector(_vector_parsed(runtime, runtime))
            self.assertEqual((selected.embedding_runtime, selected.reranker_runtime), (runtime, runtime))
        for field, parsed in (
            ("embedding_runtime", _vector_parsed(embedding_runtime="PyTorch")),
            ("reranker_runtime", _vector_parsed(reranker_runtime="llama.cpp")),
        ):
            with self.assertRaises(KaizenDenied) as caught:
                self._load_vector(parsed)
            self.assertEqual(caught.exception.code, "DENIED_CODE_VECTOR_CONFIGURATION")
            self.assertEqual(caught.exception.fields["field"], field)
            self.assertEqual(caught.exception.fields["available"], list(FOUR))
            self.assertIn(field, caught.exception.fields["message"])

    def test_vector_lanes_refuse_served_runtimes_naming_transformers(self) -> None:
        for lane in ("embedding", "reranker"):
            for runtime in SERVED:
                with self.assertRaises(KaizenDenied) as caught:
                    vector_configuration.validate_current_runtime(runtime, self.base, lane)
                fields = caught.exception.fields
                self.assertEqual(caught.exception.code, "DENIED_CODE_VECTOR_CONFIGURATION")
                self.assertEqual((fields["lane"], fields["selected"]), (lane, runtime))
                self.assertIn("transformers", fields["required_action"])
                self.assertIn(f"{lane}_runtime", fields["required_action"])
        with self.assertRaises(KaizenDenied) as caught:
            vector_configuration.validate_current_runtime("PyTorch", self.base, "embedding")
        self.assertEqual(caught.exception.fields["available"], list(FOUR))
        relative = "Scripts/python.exe" if os.name == "nt" else "bin/python"
        executable = self.base / "Python/venvs/kaizen" / relative
        executable.parent.mkdir(parents=True)
        executable.write_bytes(b"")
        with mock.patch.object(sys, "executable", str(executable)):
            vector_configuration.validate_current_runtime("transformers", self.base, "embedding")

    def test_snapshot_path_answers_through_the_transformers_resolver(self) -> None:
        model_directory = self.base / "models--Qwen--Qwen3-Embedding-8B"
        snapshot = model_directory / "snapshots" / REVISION
        snapshot.mkdir(parents=True)
        selected = self._load_vector(_vector_parsed())
        asset = SimpleNamespace(path=model_directory)
        with mock.patch.object(model_availability, "resolve_model_asset", return_value=asset):
            self.assertEqual(selected.snapshot_path("embedding"), snapshot)
            self.assertEqual(
                model_availability.transformers_snapshot("hub/models--Qwen--Qwen3-Embedding-8B", REVISION),
                snapshot,
            )
            shutil.rmtree(snapshot)
            with self.assertRaises(RuntimeError) as missing:
                model_availability.transformers_snapshot("hub/models--Qwen--Qwen3-Embedding-8B", REVISION)
            self.assertIn("transformers", str(missing.exception))
            with self.assertRaises(KaizenDenied) as caught:
                selected.snapshot_path("reranker", "2" * 40)
        self.assertEqual(caught.exception.code, "DENIED_CODE_VECTOR_MODEL_LOCATION")
        self.assertEqual(caught.exception.fields["lane"], "reranker")
        self.assertEqual(caught.exception.fields["revision"], "2" * 40)

    def test_reviewer_lane_admits_served_runtimes_and_refuses_the_rest(self) -> None:
        for runtime in SERVED:
            selected = self._load_reviewer(_reviewer_parsed(runtime=runtime, model="m", filename_gen_prompt=PROMPT))
            self.assertEqual((selected.runtime, selected.base_url, selected.model_id), (runtime, None, "m"))
        with self.assertRaises(AuditError) as caught:
            self._load_reviewer(_reviewer_parsed(runtime="transformers", model="m", filename_gen_prompt=PROMPT))
        self.assertEqual(caught.exception.code, reviewer.CONFIGURATION_DENIAL)
        self.assertIn("transformers", str(caught.exception))
        for runtime in SERVED:
            self.assertIn(runtime, caught.exception.required_action)
        with self.assertRaises(AuditError) as caught:
            self._load_reviewer(_reviewer_parsed(runtime="llama.cpp", model="m", filename_gen_prompt=PROMPT))
        self.assertEqual(caught.exception.code, reviewer.CONFIGURATION_DENIAL)
        self.assertIn("runtime", str(caught.exception))
        for runtime in FOUR:
            self.assertIn(runtime, str(caught.exception))

    def test_reviewer_base_url_is_a_loopback_address_of_a_served_runtime(self) -> None:
        selected = self._load_reviewer(_reviewer_parsed(
            runtime="ollama", base_url="http://localhost:11435/", model="m", filename_gen_prompt=PROMPT,
        ))
        self.assertEqual(selected.base_url, "http://localhost:11435")
        for lane in (
            {"runtime": "vllm", "base_url": "https://127.0.0.1:8000"},
            {"runtime": "vllm", "base_url": "http://example.org:8000"},
            {"runtime": "llama_cpp", "base_url": "http://127.0.0.1:8080"},
        ):
            with self.assertRaises(AuditError) as caught:
                self._load_reviewer(_reviewer_parsed(model="m", filename_gen_prompt=PROMPT, **lane))
            self.assertEqual(caught.exception.code, reviewer.CONFIGURATION_DENIAL)
            self.assertIn("base_url", str(caught.exception))

    def test_review_contract_hash_covers_the_runtime(self) -> None:
        hashes = {
            reviewer._review_contract_sha256(PROMPT, runtime=runtime, name_should=24, name_must=64)
            for runtime in SERVED
        }
        self.assertEqual(len(hashes), len(SERVED))
        ollama = self._load_reviewer(_reviewer_parsed(runtime="ollama", model="m", filename_gen_prompt=PROMPT))
        vllm = self._load_reviewer(_reviewer_parsed(runtime="vllm", model="m", filename_gen_prompt=PROMPT))
        self.assertNotEqual(ollama.review_contract_sha256, vllm.review_contract_sha256)

    def test_resolvers_answer_for_their_runtime_without_a_server(self) -> None:
        profile = self.base / "llama.cpp" / "active.json"
        profile.parent.mkdir()
        executable = profile.parent / "llama-server.exe"
        executable.write_bytes(b"fixture")
        identity = processes.ProcessIdentity(123, 456, processes.canonical(executable))
        for target, name, answer in (
            (processes, "selected_processes", (identity,)),
            (processes, "capture", identity),
            (listeners, "listener_pids", frozenset({123})),
        ):
            patcher = mock.patch.object(target, name, return_value=answer)
            patcher.start()
            self.addCleanup(patcher.stop)
        requests = _Requests({"data": [{"id": "qwen3-coder-30b-a3b-q4-k-m"}, {"id": "other"}]})
        with mock.patch.object(model_availability, "request_json", requests):
            with self.assertRaises(RuntimeError) as caught:
                model_availability.served_models("llama_cpp", devroot=self.base, base_url=None)
            self.assertIn("llama_cpp", str(caught.exception))
            self.assertEqual(requests.urls, [])
            profile.write_text(json.dumps({
                "runtime": "llama.cpp", "active": True, "base_url": "http://127.0.0.1:8080/v1/",
                "schema_version": 1, "selection_id": "fixture", "executable": str(executable),
            }), encoding="utf-8", newline="\n")
            self.assertEqual(
                model_availability.served_models("llama_cpp", devroot=self.base, base_url=None),
                ("http://127.0.0.1:8080/v1", frozenset({"qwen3-coder-30b-a3b-q4-k-m", "other"})),
            )
            self.assertEqual(requests.urls, ["http://127.0.0.1:8080/v1/models"])
        requests = _Requests({"models": [{"name": "qwen3:8b", "model": "qwen3:8b"}]})
        with mock.patch.object(model_availability, "request_json", requests):
            self.assertEqual(
                model_availability.served_models("ollama", devroot=self.base, base_url=None),
                ("http://127.0.0.1:11434/v1", frozenset({"qwen3:8b"})),
            )
            self.assertEqual(
                model_availability.served_models("ollama", devroot=self.base, base_url="http://localhost:11435"),
                ("http://localhost:11435/v1", frozenset({"qwen3:8b"})),
            )
            self.assertEqual(
                requests.urls,
                ["http://127.0.0.1:11434/api/tags", "http://localhost:11435/api/tags"],
            )
        requests = _Requests({"object": "list", "data": [{"id": "Qwen/Qwen3-8B"}]})
        with mock.patch.object(model_availability, "request_json", requests):
            self.assertEqual(
                model_availability.served_models("vllm", devroot=self.base, base_url=None),
                ("http://127.0.0.1:8000/v1", frozenset({"Qwen/Qwen3-8B"})),
            )
            self.assertEqual(requests.urls, ["http://127.0.0.1:8000/v1/models"])
        with mock.patch.object(model_availability, "request_json", _Requests({"data": []})):
            with self.assertRaises(RuntimeError) as caught:
                model_availability.served_models("ollama", devroot=self.base, base_url=None)
            self.assertIn("ollama", str(caught.exception))
            self.assertIn("/api/tags", str(caught.exception))
        with mock.patch.object(model_availability, "request_json", _Requests(ConnectionRefusedError("refused"))):
            with self.assertRaises(RuntimeError) as caught:
                model_availability.served_models("vllm", devroot=self.base, base_url=None)
            self.assertEqual(str(caught.exception), "the vllm server at http://127.0.0.1:8000 did not answer: refused")
            with self.assertRaises(RuntimeError) as caught:
                model_availability.served_models("llama_cpp", devroot=self.base, base_url=None)
            self.assertEqual(
                str(caught.exception), "llama_cpp not_ready: server at http://127.0.0.1:8080/v1 did not answer: refused"
            )
        with self.assertRaises(RuntimeError) as caught:
            model_availability.served_models("transformers", devroot=self.base, base_url=None)
        self.assertIn("transformers", str(caught.exception))

    def test_reviewer_advisories_name_the_selected_runtime(self) -> None:
        def review(runtime: str, model_id: str | None, served: object) -> reviewer.ReviewerResult:
            with mock.patch.object(reviewer, '_configuration', return_value=_review_configuration(runtime, model_id)):
                with mock.patch.object(reviewer, 'served_models', side_effect=served):
                    return reviewer.review_names((), workspace=self.base, devroot=self.base, limits=LIMITS)

        result = review("ollama", None, [("http://127.0.0.1:11434/v1", frozenset({"m"}))])
        self.assertEqual((result.state, result.runtime, result.model_id), ("unconfigured", "ollama", None))
        self.assertTrue(result.findings[0].message.startswith("ollama filename review is unconfigured"))
        result = review("vllm", "m", RuntimeError("the vllm server at http://127.0.0.1:8000 did not answer: refused"))
        self.assertEqual((result.state, result.runtime, result.model_id), ("unavailable", "vllm", "m"))
        self.assertEqual(
            result.findings[0].message,
            "vllm filename review is unavailable: the vllm server at http://127.0.0.1:8000 did not answer: refused",
        )
        result = review("llama_cpp", "m", [("http://127.0.0.1:8080/v1", frozenset({"other"}))])
        self.assertEqual(result.state, "unavailable")
        self.assertIn("not advertised by the llama_cpp server", result.findings[0].message)
        result = review("llama_cpp", "m", [("http://127.0.0.1:8080/v1", frozenset({"m"}))])
        self.assertEqual((result.state, result.runtime, result.findings, result.cache_rows), ("configured", "llama_cpp", (), ()))


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        "kaizen_components.verify.code_audit.reviewer",
        "kaizen_components.verify.code_line_audit_scan",
        "kaizen_components.code_vectors.configuration",
        "kaizen_components.denials",
        "kaizen_components.model_availability",
        "kaizen_components.paths",
    ],
    "effect": "filesystem",
}



if __name__ == "__main__":
    unittest.main()
