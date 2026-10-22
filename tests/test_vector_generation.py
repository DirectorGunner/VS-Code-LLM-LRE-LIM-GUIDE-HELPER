"""Production generation through an isolated typed shard with a deterministic fake embedder."""

from __future__ import annotations

import hashlib
from contextlib import nullcontext
import json
import os
from pathlib import Path
import shutil
import sqlite3
from types import SimpleNamespace
import unittest
from unittest import mock

from kaizen_components import vector_registry, vector_store
from kaizen_components.code_vectors import embedding, generation, generation_files, profiles
from kaizen_components.code_vectors.chunking import chunk_source
from kaizen_components.code_vectors.shard_schema import pack_f32
from kaizen_components.denials import KaizenDenied
from kaizen_components.manage import vector_commands
from kaizen_components.vector_funnel import FunnelService
from tests import test_vector_test_embeds as fixture


REVISION = "a" * 40
VECTOR = [0.5] * 4096


class EmbedRuntime:
    """Record exact document inputs; never load a tokenizer, model, GPU, or network client."""

    def __init__(self):
        self.inputs = []
        self.closed = False

    def token_count(self, text):
        return len(text)

    def embed(self, texts, *, batch_size):
        self.inputs.extend(texts)
        return [list(VECTOR) for _text in texts]

    def close(self):
        self.closed = True


class ProductionGenerationChecks(unittest.TestCase):
    def setUp(self):
        self.base = Path(os.environ["KAIZEN_TEST_FIXTURE_ROOT"]) / "vector-generation"
        self.base.mkdir(parents=True)
        self.addCleanup(self._remove)
        self.workspace = self.base / "project"
        self.workspace.mkdir()
        self.control = sqlite3.connect(":memory:")
        self.addCleanup(self.control.close)
        self.control.executescript(
            "CREATE TABLE verification_code_inventory_state (state_id INTEGER, inventory_revision INTEGER);"
            "INSERT INTO verification_code_inventory_state VALUES (1,7);"
            "CREATE TABLE verification_code_directories (directory_id INTEGER, path TEXT);"
            "INSERT INTO verification_code_directories VALUES (1,'');"
            "CREATE TABLE verification_code_files (file_id INTEGER, directory_id INTEGER, filename TEXT,"
            "content_sha256 TEXT, total_line_count INTEGER, blank_line_count INTEGER);"
        )
        self.service = FunnelService("code-vectors", "code", self.base / "shard.db")
        self.addCleanup(self.service.close)
        self.sources = {}
        for file_id in range(1, 7):
            self._source(file_id, f"def read_{file_id}():\n    return {file_id}\n")
        self.runtime = EmbedRuntime()
        self.operations = []
        self.prepare_options = {}
        patches = (
            mock.patch.object(vector_store, "request", side_effect=self._request),
            mock.patch.object(generation_files, "read_retry", side_effect=lambda operation: operation(self.control)),
            mock.patch.object(profiles, "read_retry", side_effect=lambda operation: operation(self.control)),
            mock.patch.object(generation, "prepare_vector_build", side_effect=self._prepare),
            mock.patch.object(generation, "installed_model_artifacts", return_value=[]),
            mock.patch.object(generation, "validate_current_runtime"),
            mock.patch.object(generation, "resolve_embedding_model_path", return_value=self.base),
            mock.patch.object(generation, "QwenEmbeddingRuntime", return_value=self.runtime),
            mock.patch.object(profiles.status_projection, "project", return_value=True),
        )
        for patch in patches:
            self.enterContext(patch)

    def _remove(self):
        shutil.rmtree(self.base)
        self.assertFalse(self.base.exists())

    def _source(self, file_id, text):
        path = self.workspace / f"source_{file_id}.py"
        path.write_text(text, encoding="utf-8", newline="")
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        self.control.execute("DELETE FROM verification_code_files WHERE file_id=?", (file_id,))
        self.control.execute("INSERT INTO verification_code_files VALUES (?,1,?,?,?,?)",
                             (file_id, path.name, digest, len(text.splitlines()),
                              sum(not line.strip() for line in text.splitlines())))
        self.sources[file_id] = text

    def _request(self, corpus_id, op, args=None):
        self.assertEqual(corpus_id, "code-vectors")
        self.operations.append(op)
        return self.service.handle({"op": op, "args": args or {}})

    def _prepare(self, **kwargs):
        self.prepare_options = kwargs
        plans, selected_profiles = [], {}
        expected = {"file": len(self.sources), "chunk": sum(
            len(chunk_source(text, ".py")) for text in self.sources.values())}
        for scope, key in (("file", 1), ("chunk", 2)):
            spec = profiles._profile_spec(scope, REVISION)
            held = vector_store.profile_read("code-vectors", scope=scope, profile_key=key)["profiles"]
            state = held[0]["state"] if held else "building"
            selected_profiles[scope] = {"profile_key": key, "state": state, **spec}
            plan = {"scope": scope, "profile_key": key, "profile_id": spec["profile_id"],
                    "profile_sha256": spec["profile_sha256"], "mode": "existing" if held else "new",
                    "expect_state": state if held else None, "reset_failed": False,
                    "expected_vector_count": expected[scope]}
            if not held:
                plan.update({name: spec[name] for name in fixture.COLUMNS})
            plans.append(plan)
        control = vector_store.build_state("code-vectors")["control"]
        vector_store.build_prepare(
            "code-vectors", checked_at=fixture.STAMP, inventory_revision=7, lease_token="lease",
            lease_expires_at=fixture.STAMP, expect_control_state=control["state"],
            profiles=plans, calibration=fixture.CALIBRATION, projection=fixture.PROJECTION)
        return {"file_profile": selected_profiles["file"], "chunk_profile": selected_profiles["chunk"],
                "lease_token": "lease", "fenced_inventory_revision": 7,
                "capacity": {"state": "ready", "audited_file_count": len(self.sources),
                             "committed_target_vector_count": self._count("file") + self._count("chunk")}}

    def _run(self, **options):
        return generation.vector_update(devroot=self.base, workspace=self.workspace,
                                        runtime="configured-test", revision=REVISION, **options)

    def _count(self, scope):
        return int(self.service.conn.execute(f"SELECT COUNT(*) FROM code_vector_{scope}_f32").fetchone()[0])

    def _state(self):
        return vector_store.build_state("code-vectors")["control"]["state"]

    def test_uncapped_generation_writes_searchable_vectors_and_waits_for_activation(self):
        result = self._run()
        self.assertEqual((result["generated_file_vectors"], result["generated_chunk_vectors"]), (6, 6))
        self.assertEqual((self._count("file"), self._count("chunk")), (6, 6))
        self.assertIsNone(result["scope"]["max_files"])
        self.assertEqual(result["completion"]["state"], "awaiting_promotion")
        self.assertEqual(self._state(), "awaiting_promotion")
        self.assertEqual(len(result["completion"]["promotion_confirmation_sha256"]), 64)
        self.assertNotIn("vector/test-embed-commit", self.operations)
        self.assertEqual(self.service.conn.execute("SELECT COUNT(*) FROM code_vector_test_embeds").fetchone()[0], 0)
        self.assertEqual(self.service.conn.execute(
            "SELECT COUNT(*) FROM code_vector_file_status WHERE state='ready'").fetchone()[0], 6)
        ranked = vector_store.search("code-vectors", vector=pack_f32(VECTOR), limit=6,
                                     scope="file", storage="float32", profile_key=1)
        self.assertEqual({row["id"] for row in ranked}, set(range(1, 7)))
        self.assertTrue(self.runtime.closed)

    def test_five_file_pass_is_incomplete_and_uncapped_resume_embeds_only_remaining_file(self):
        partial = self._run(max_files=5)
        self.assertEqual(partial["completion"]["state"], "incomplete")
        self.assertEqual(partial["completion"]["coverage"]["file"]["remaining"], 1)
        self.assertNotIn("promotion_confirmation_sha256", partial["completion"])
        self.assertEqual(self._state(), "interrupted")
        self.runtime.inputs.clear()
        result = self._run()
        self.assertEqual((result["generated_file_vectors"], result["generated_chunk_vectors"]), (1, 1))
        self.assertEqual(len(self.runtime.inputs), 2)
        self.assertEqual(result["completion"]["state"], "awaiting_promotion")

    def test_path_selection_stays_partial_until_whole_corpus_coverage(self):
        result = self._run(path_prefix="source_3.py")
        self.assertEqual((self._count("file"), self._count("chunk")), (1, 1))
        self.assertEqual(result["completion"]["state"], "incomplete")
        self.assertEqual(result["completion"]["coverage"]["chunk"]["remaining"], 5)

    def test_scoped_projection_does_not_credit_unrelated_existing_payloads(self):
        self._run(max_files=5)
        with mock.patch.object(vector_registry, "VECTORS_ROOT", self.base / "vectors"):
            selected = profiles.prepare_vector_build(
                workspace=self.workspace, revision=REVISION, path_prefix="source_6.py")
            full = profiles.prepare_vector_build(
                workspace=self.workspace, revision=REVISION, existing_lease_token=selected["lease_token"])
        self.assertTrue(selected["capacity"]["conservative"])
        self.assertEqual(selected["capacity"]["committed_target_vector_count"], 0)
        self.assertEqual(selected["capacity"]["remaining_vector_count"], 2)
        self.assertFalse(full["capacity"]["conservative"])
        self.assertEqual(full["capacity"]["committed_target_vector_count"], 10)
        self.assertEqual(full["capacity"]["remaining_vector_count"], 2)

    def test_active_pair_finishes_without_requesting_promotion(self):
        self._run()
        for scope in ("file", "chunk"):
            self.service.conn.execute(f"UPDATE code_vector_{scope}_profiles SET state='active'")
        result = self._run()
        self.assertEqual(result["completion"]["state"], "active")
        self.assertEqual(self._state(), "idle")
        self.assertNotIn("promotion_confirmation_sha256", result["completion"])

    def test_source_change_is_rejected_and_runtime_is_closed(self):
        (self.workspace / "source_1.py").write_text("changed", encoding="utf-8")
        with self.assertRaises(KaizenDenied) as denied:
            self._run()
        self.assertEqual(denied.exception.code, "DENIED_CODE_VECTOR_SOURCE_CHANGED")
        self.assertEqual(self._count("file"), 0)
        self.assertEqual(self._state(), "interrupted")
        self.assertTrue(self.runtime.closed)

    def test_capacity_confirmation_precedes_embedding_runtime(self):
        def approval_required(**kwargs):
            result = self._prepare(**kwargs)
            result["capacity"]["state"] = "approval_required"
            return result
        with mock.patch.object(generation, "prepare_vector_build", side_effect=approval_required), \
                mock.patch.object(generation, "QwenEmbeddingRuntime") as create_runtime:
            with self.assertRaises(KaizenDenied) as denied:
                self._run()
        self.assertEqual(denied.exception.code, "DENIED_CODE_VECTOR_CAPACITY_APPROVAL_REQUIRED")
        create_runtime.assert_not_called()
        self.assertEqual((self._count("file"), self._count("chunk")), (0, 0))

    def test_oversized_chunk_is_rejected_before_encode(self):
        self._source(1, "def enormous():\n    return '" + "x" * 100 + "'\n")
        with mock.patch.object(generation, "FILE_CONTEXT_LIMIT", 50):
            with self.assertRaises(KaizenDenied) as denied:
                self._run()
        self.assertEqual(denied.exception.code, "DENIED_CODE_VECTOR_CHUNK_CONTEXT_VIOLATION")
        self.assertEqual(denied.exception.fields["path"], "source_1.py")
        self.assertEqual(self.runtime.inputs, [])
        self.assertEqual(self._state(), "interrupted")

    def test_whole_file_context_violation_cannot_be_hidden_by_small_chunks(self):
        self._source(1, "def alpha():\n    return 1\n\ndef beta():\n    return 2\n")
        with mock.patch.object(generation, "FILE_CONTEXT_LIMIT", 40):
            with self.assertRaises(KaizenDenied) as denied:
                self._run()
        self.assertEqual(denied.exception.code, "DENIED_CODE_VECTOR_FILE_CONTEXT_VIOLATION")
        self.assertEqual(self._state(), "interrupted")
        self.assertNotIn("vector/profile-validate", self.operations)

    def test_replacement_chunk_reusing_an_id_is_reembedded(self):
        self._run()
        self._source(6, "def replacement():\n    return 60\n")
        old_id = vector_store.chunks_for_file("code-vectors", 6)[0]["chunk_id"]
        self.runtime.inputs.clear()
        result = self._run()
        new_id = vector_store.chunks_for_file("code-vectors", 6)[0]["chunk_id"]
        self.assertEqual(old_id, new_id)
        self.assertEqual(result["generated_file_vectors"], 1)
        self.assertEqual(result["generated_chunk_vectors"], 1)
        self.assertTrue(any("replacement" in text for text in self.runtime.inputs))
        self.assertEqual(self._count("chunk"), 6)

    def test_unselected_stale_file_prevents_promotion_despite_complete_counts(self):
        self._run()
        self._source(6, "def changed_outside_selection():\n    return 60\n")
        with self.assertRaises(KaizenDenied) as denied:
            self._run(path_prefix="source_1.py")
        self.assertEqual(denied.exception.code, "DENIED_CODE_VECTOR_SOURCE_COVERAGE")
        self.assertEqual(denied.exception.fields["path"], "source_6.py")
        self.assertEqual(self._state(), "interrupted")

    def test_unselected_source_edit_outside_inventory_prevents_promotion(self):
        self._run()
        (self.workspace / "source_6.py").write_text("changed", encoding="utf-8")
        with self.assertRaises(KaizenDenied) as denied:
            self._run(path_prefix="source_1.py")
        self.assertEqual(denied.exception.code, "DENIED_CODE_VECTOR_SOURCE_COVERAGE")
        self.assertEqual(denied.exception.fields["reason"], "source differs from the captured inventory")
        self.assertEqual(self._state(), "interrupted")

    def test_inventory_and_lease_fences_still_reject_commits(self):
        self._prepare()
        source = generation_files._files_in_scope()[0]
        with self.assertRaises(KaizenDenied) as denied:
            generation_files._commit_file_vector(profile_key=1, source=source, vector=VECTOR,
                token_count=5, revision=8, lease_token="lease", checked_at=fixture.STAMP)
        self.assertEqual(denied.exception.code, "DENIED_CODE_VECTOR_COMMIT_FENCE")
        with self.assertRaises(KaizenDenied) as denied:
            generation_files._commit_file_vector(profile_key=1, source=source, vector=VECTOR,
                token_count=5, revision=7, lease_token="wrong", checked_at=fixture.STAMP)
        self.assertEqual(denied.exception.code, "DENIED_CODE_VECTOR_COMMIT_FENCE")
        self.assertEqual(self._count("file"), 0)

    def test_full_scope_missing_coverage_denies_instead_of_claiming_completion(self):
        with mock.patch.object(generation_files, "_files_in_scope", return_value=[]):
            with self.assertRaises(KaizenDenied) as denied:
                self._run()
        self.assertEqual(denied.exception.code, "DENIED_CODE_VECTOR_COVERAGE_INCOMPLETE")
        self.assertEqual(self._state(), "interrupted")

    def test_mixed_active_candidate_pair_is_never_demoted(self):
        self._run()
        self.service.conn.execute("UPDATE code_vector_file_profiles SET state='active'")
        with self.assertRaises(KaizenDenied) as denied:
            self._run()
        self.assertEqual(denied.exception.code, "DENIED_CODE_VECTOR_PROFILE_PAIR")
        self.assertEqual(vector_store.profile_read(
            "code-vectors", scope="file", profile_key=1)["profiles"][0]["state"], "active")


class EmbeddingInputChecks(unittest.TestCase):
    def test_structured_selection_values_deny_before_preparation(self):
        invalid = (True, False, 0, -1, 1.0, "1", "", [], {})
        with mock.patch.object(generation, "prepare_vector_build") as prepare, \
                mock.patch.object(generation_files, "selected_file_ids") as selected:
            for field, code, values in (
                ("batch_size", "DENIED_CODE_VECTOR_BATCH_SIZE", (*invalid, None, 65)),
                ("max_files", "DENIED_CODE_VECTOR_MAX_FILES", invalid),
            ):
                for value in values:
                    with self.subTest(field=field, value=value), self.assertRaises(KaizenDenied) as denied:
                        generation.vector_update(devroot=Path("."), **{field: value})
                    self.assertEqual(denied.exception.code, code)
                    self.assertIn("integer", denied.exception.fields["required_action"])
        prepare.assert_not_called()
        selected.assert_not_called()

    def test_exact_integer_batch_endpoints_reach_preparation(self):
        with mock.patch.object(generation, "prepare_vector_build", side_effect=RuntimeError("prepared")), \
                mock.patch.object(generation_files, "selected_file_ids"):
            for batch_size in (1, 64):
                with self.subTest(batch_size=batch_size), self.assertRaisesRegex(RuntimeError, "prepared"):
                    generation.vector_update(devroot=Path("."), batch_size=batch_size)

    def test_adapter_defaults_only_missing_batch_and_preserves_explicit_values(self):
        configuration = SimpleNamespace(
            snapshot_path=lambda *args: Path("selected-model"),
            embedding_runtime="transformers", payload=lambda: {},
        )
        with mock.patch.object(vector_commands, "_workspace", return_value=Path(".")), \
                mock.patch.object(vector_commands, "_devroot", return_value=Path(".")), \
                mock.patch.object(vector_commands, "load_code_vector_configuration", return_value=configuration), \
                mock.patch.object(vector_store, "funnel_lifecycle", side_effect=lambda _corpus: nullcontext({})), \
                mock.patch.object(generation, "vector_update", return_value={"status": "OK"}) as update:
            omitted = SimpleNamespace(action="vector-update", model_revision=REVISION)
            vector_commands.code_vectors(omitted)
            self.assertEqual(update.call_args.kwargs["batch_size"], 16)
            for value in (None, 0, False, True, 1.0, "1", "", [], {}, 1, 64):
                with self.subTest(value=value):
                    args = SimpleNamespace(action="vector-update", model_revision=REVISION,
                                           batch_size=value, max_files=value)
                    vector_commands.code_vectors(args)
                    self.assertIs(update.call_args.kwargs["max_files"], value)
                    if value is None:
                        self.assertEqual(update.call_args.kwargs["batch_size"], 16)
                    else:
                        self.assertIs(update.call_args.kwargs["batch_size"], value)

    def test_context_guard_precedes_encode_for_document_and_prefixed_query(self):
        runtime = embedding.QwenEmbeddingRuntime.__new__(embedding.QwenEmbeddingRuntime)
        runtime.model = mock.Mock()
        runtime.token_count = lambda text: len(text)
        with mock.patch.object(embedding, "FILE_CONTEXT_LIMIT", 10):
            for text, query in (("x" * 11, False), ("x", True)):
                with self.subTest(query=query), self.assertRaises(KaizenDenied) as denied:
                    runtime.embed([text], query=query)
                self.assertEqual(denied.exception.code, "DENIED_CODE_VECTOR_INPUT_CONTEXT")
        runtime.model.encode.assert_not_called()

    def test_profile_pair_versions_source_policy_without_reusing_stored_identity(self):
        for scope in ("file", "chunk"):
            with self.subTest(scope=scope):
                spec = profiles._profile_spec(scope, REVISION)
                config = json.loads(spec["generator_config_json"])
                self.assertTrue(spec["profile_id"].endswith("-v2"))
                self.assertEqual(config["input_unit_policy"], spec["context_policy"])
                self.assertEqual(config["source_newlines"], "lf")


KAIZEN_TEST_DECLARATIONS = {
    "lane": "platform",
    "subjects": [
        "kaizen_components.code_vectors.embedding",
        "kaizen_components.code_vectors.generation",
        "kaizen_components.code_vectors.generation_files",
        "kaizen_components.code_vectors.profiles",
        "kaizen_components.manage.vector_commands",
        "kaizen_components.vector_funnel",
        "kaizen_components.vector_store",
    ],
    "effect": "database",
}


if __name__ == "__main__":
    unittest.main()
