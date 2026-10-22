"""Isolated test-embed storage, profile identity fencing, and production selection admission."""

from __future__ import annotations

import json
import shutil
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from kaizen_components import paths, vector_store
from kaizen_components.code_vectors import generation, generation_files, profiles
from kaizen_components.denials import KaizenDenied
from kaizen_components.savmi import help_text
from kaizen_components.vector_funnel import FunnelService, MUTATION_SCHEMA_VERSION

STAMP = "2026-09-14T03:00:00+00:00"
NEW_HASH = "b" * 64
COLUMNS = ("generator_id", "generator_revision", "dimensions", "storage_type", "context_policy",
           "distance_metric", "generator_config_json")
STORED = ("generator", "revision", 4096, "float32", "policy", "cosine", "{}")
RESTAMPED = ("generator", "revision-next", 4096, "float32", "policy", "cosine",
             '{"attention_implementation":"next"}')
VECTOR = [0.5] * 4096
CALIBRATION = {
    "storage_layout_id": "layout", "storage_type": "float32", "dimensions": 4096,
    "raw_bytes_per_vector": 16384, "baseline_sample_vector_count": 10000,
    "baseline_allocated_page_bytes": 168988672, "baseline_peak_transient_bytes": 3944983,
    "calibration_version": 1, "last_checked": STAMP,
}
PROJECTION = {
    "storage_layout_id": "layout", "file_profile_key": 1, "chunk_profile_key": 2,
    "inventory_revision": 7, "projection_sha256": "0" * 64, "audited_file_count": 1,
    "eligible_file_vector_count": 1, "eligible_chunk_vector_count": 2, "eligible_vector_count": 3,
    "committed_target_vector_count": 0, "remaining_vector_count": 3,
    "effective_bytes_per_vector": 16384, "projected_persistent_bytes": 49152,
    "projected_remaining_payload_bytes": 49152, "reusable_page_bytes": 0,
    "projected_filesystem_growth_bytes": 49152, "peak_transient_bytes": 0,
    "required_free_bytes": 49152, "available_free_bytes": 1000000,
    "projected_remaining_bytes": 950848, "calculation_source": "shipped_baseline",
    "state": "ready", "approval_kind": None, "confirmed_projection_sha256": None,
    "confirmed_at": None, "last_checked": STAMP,
}
# scope: (key, profile id, state, payload owner ids); every row carries STORED and its stored hash
PROFILES = {
    "file": ((1, "file-drifted", "building", ()), (3, "file-served", "ready", (7,))),
    "chunk": ((2, "chunk-drifted", "failed", ()),),
}


def _stored(key: int) -> str:
    """The hash a profile row was inserted with; the profile tables index it UNIQUE."""
    return f"{key:064x}"


class TestEmbedChecks(unittest.TestCase):
    def setUp(self):
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M")
        self.base = paths.WORK_ROOT / f"{stamp}_vector_test_embeds_run"
        self.base.mkdir(parents=True, exist_ok=True)
        self.service = FunnelService("code-vectors", "code", self.base / "shard.db")
        self.addCleanup(self._close)
        for scope, rows in PROFILES.items():
            owner = "file_id" if scope == "file" else "chunk_id"
            for key, profile_id, state, ids in rows:
                self.service.conn.execute(
                    f"INSERT INTO code_vector_{scope}_profiles (profile_key,profile_id,"
                    f"{','.join(COLUMNS)},profile_sha256,state,expected_vector_count,"
                    "committed_vector_count,failure_code,created_at,updated_at) VALUES "
                    "(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (key, profile_id, *STORED, _stored(key), state, len(ids), len(ids),
                     "SMOKE" if state == "failed" else None, STAMP, STAMP))
                for owner_id in ids:
                    self.service.conn.execute(
                        f"INSERT INTO code_vector_{scope}_f32 (profile_key,{owner},vector) "
                        "VALUES (?,?,vector32(?))", (key, owner_id, json.dumps(VECTOR)))
        patch = mock.patch.object(vector_store, "request", side_effect=self._request)
        patch.start()
        self.addCleanup(patch.stop)

    def _close(self):
        self.service.close()
        shutil.rmtree(self.base, True)

    def _request(self, corpus_id, op, args=None):
        return self.service.handle({"op": op, "args": args or {}})

    def _handle(self, op, **args):
        return self.service.handle({"op": op, "args": {"schema": MUTATION_SCHEMA_VERSION, **args}})

    def _plan(self, scope, key, profile_id, state):
        return {"scope": scope, "profile_key": key, "profile_id": profile_id,
                "profile_sha256": NEW_HASH, "mode": "restamp", "expected_vector_count": 1,
                "reset_failed": state == "failed", "expect_state": state,
                "expect_sha256": _stored(key), **dict(zip(COLUMNS, RESTAMPED))}

    def _prepare(self, *plans):
        return self._handle(
            "vector/build-prepare", checked_at=STAMP, inventory_revision=7, lease_token="lease",
            lease_expires_at=STAMP, expect_control_state="idle", calibration=CALIBRATION,
            projection=PROJECTION, profiles=list(plans))

    def _profile(self, scope, key):
        return tuple(self.service.conn.execute(
            f"SELECT {','.join(COLUMNS)},profile_sha256,state,failure_code "
            f"FROM code_vector_{scope}_profiles WHERE profile_key=?", (key,)).fetchone())

    def _control(self):
        return tuple(self.service.conn.execute(
            "SELECT state,lease_token,file_profile_key,chunk_profile_key "
            "FROM code_vector_build_control WHERE control_id=1").fetchone())

    def _count(self, sql, *params):
        return int(self.service.conn.execute(sql, params).fetchone()[0])

    def _commit(self, scope, key, rows, lease="lease"):
        return vector_store.test_embed_commit(
            "code-vectors", scope=scope, profile_key=key, revision=7, lease_token=lease,
            checked_at=STAMP, lease_expires_at=STAMP, rows=rows)

    def test_an_empty_inactive_profile_takes_the_new_identity(self):
        answer = self._prepare(self._plan("file", 1, "file-drifted", "building"),
                               self._plan("chunk", 2, "chunk-drifted", "failed"))
        self.assertEqual(answer["status"], "OK")
        self.assertEqual(self._profile("file", 1), (*RESTAMPED, NEW_HASH, "building", None))
        self.assertEqual(self._profile("chunk", 2), (*RESTAMPED, NEW_HASH, "building", None))
        self.assertEqual(self._profile("file", 3), (*STORED, _stored(3), "ready", None))
        self.assertEqual(self._control(), ("building", "lease", 1, 2))

    def test_a_profile_holding_payload_keeps_its_identity(self):
        answer = self._prepare(self._plan("file", 3, "file-served", "ready"),
                               self._plan("chunk", 2, "chunk-drifted", "failed"))
        self.assertEqual(answer["status"], "DENIED")
        self.assertEqual(answer["code"], "DENIED_VECTOR_PRECONDITION")
        self.assertEqual(answer["precondition"], "profile_payload_empty")
        self.assertEqual((answer["scope"], answer["profile_key"]), ("file", 3))
        self.assertEqual(self._profile("file", 3), (*STORED, _stored(3), "ready", None))
        self.assertEqual(self._profile("chunk", 2), (*STORED, _stored(2), "failed", "SMOKE"))
        self.assertEqual(self._control()[0], "idle")

    def test_a_restamp_of_an_active_profile_is_refused_before_the_shard(self):
        answer = self._prepare(self._plan("file", 1, "file-drifted", "active"),
                               self._plan("chunk", 2, "chunk-drifted", "failed"))
        self.assertEqual(answer["status"], "DENIED")
        self.assertEqual(answer["code"], "DENIED_VECTOR_MUTATION_FIELD")
        self.assertEqual(answer["field"], "profiles[0].expect_state")
        self.assertEqual(self._profile("file", 1), (*STORED, _stored(1), "building", None))

    def test_the_plan_restamps_only_an_empty_inactive_drifted_profile(self):
        spec = profiles._profile_spec("file", "rev")

        def read(state, payload_rows, stored_hash="drift"):
            row = {"profile_key": 5, "state": state, "profile_sha256": stored_hash,
                   "payload_rows": payload_rows}
            with mock.patch.object(vector_store, "profile_read",
                                   return_value={"profiles": [row], "next_profile_key": 6}):
                return profiles._profile_plan("file", "rev")

        key, stamped, plan, committed = read("building", 0)
        self.assertEqual((key, committed, stamped["state"]), (5, 0, "building"))
        self.assertEqual((plan["mode"], plan["expect_sha256"], plan["expect_state"]),
                         ("restamp", "drift", "building"))
        self.assertEqual(plan["profile_sha256"], spec["profile_sha256"])
        self.assertEqual(plan["generator_config_json"], spec["generator_config_json"])
        self.assertEqual({name: plan[name] for name in COLUMNS},
                         {name: spec[name] for name in COLUMNS})
        key, stamped, plan, committed = read("failed", 0)
        self.assertEqual((plan["mode"], plan["reset_failed"], stamped["state"]),
                         ("restamp", True, "building"))
        for state, payload_rows in (("building", 2), ("ready", 1), ("active", 0)):
            with self.assertRaises(KaizenDenied) as denied:
                read(state, payload_rows)
            self.assertEqual(denied.exception.code, "DENIED_CODE_VECTOR_PROFILE_IDENTITY_DRIFT")
            self.assertEqual(denied.exception.fields["payload_rows"], payload_rows)
            self.assertEqual(denied.exception.fields["state"], state)
        key, stamped, plan, committed = read("ready", 3, stored_hash=spec["profile_sha256"])
        self.assertEqual((plan["mode"], committed), ("existing", 3))
        self.assertNotIn("expect_sha256", plan)

    def test_total_file_selection_is_optional_and_not_arbitrarily_capped(self):
        with mock.patch.object(generation, "prepare_vector_build") as prepare, \
                mock.patch.object(generation_files, "selected_file_ids") as selected:
            prepare.side_effect = RuntimeError("preparation reached")
            for max_files in (None, 5, 400):
                with self.assertRaisesRegex(RuntimeError, "preparation reached"):
                    generation.vector_update(devroot=Path("."), max_files=max_files)
                self.assertEqual(prepare.call_args.kwargs["max_files"], max_files)
            with self.assertRaises(KaizenDenied) as denied:
                generation.vector_update(devroot=Path("."), max_files=0)
            self.assertEqual(denied.exception.code, "DENIED_CODE_VECTOR_MAX_FILES")
        self.assertEqual((prepare.call_count, selected.call_count), (3, 3))

    def test_test_embeds_land_in_the_test_table_and_nowhere_else(self):
        self.assertEqual(self._prepare(self._plan("file", 1, "file-drifted", "building"),
                                       self._plan("chunk", 2, "chunk-drifted", "failed"))["status"],
                         "OK")
        file_row = {"path": "a.py", "line_start": 1, "line_end": 3, "vector": VECTOR}
        answer = self._commit("file", 1, [file_row])
        self.assertEqual((answer["committed"], answer["test_embed_rows"], answer["payload_rows"]),
                         (1, 1, 0))
        answer = self._commit("chunk", 2, [
            {"path": "a.py", "line_start": n, "line_end": n, "vector": VECTOR}
            for n in (1, 3)])
        self.assertEqual((answer["committed"], answer["test_embed_rows"], answer["payload_rows"]),
                         (2, 2, 0))
        answer = self._commit("file", 1, [file_row])
        self.assertEqual((answer["committed"], answer["test_embed_rows"]), (1, 1))
        self.assertEqual(self._count("SELECT COUNT(*) FROM code_vector_test_embeds"), 3)
        self.assertEqual(self._count(
            "SELECT COUNT(*) FROM code_vector_test_embeds WHERE profile_key=2 AND scope='chunk' "
            "AND path='a.py' AND line_start=3 AND line_end=3"), 1)
        self.assertEqual(self._count("SELECT COUNT(*) FROM code_vector_file_f32 WHERE profile_key=1"), 0)
        self.assertEqual(self._count("SELECT COUNT(*) FROM code_vector_chunk_f32 WHERE profile_key=2"), 0)
        self.assertEqual(self._count("SELECT COUNT(*) FROM code_vector_file_f32 WHERE profile_key=3"), 1)
        with self.assertRaises(KaizenDenied) as denied:
            self._commit("file", 1, [file_row], lease="another")
        self.assertEqual(denied.exception.code, "DENIED_VECTOR_PRECONDITION")
        self.assertEqual(denied.exception.fields["precondition"], "build_fence")
        with self.assertRaises(KaizenDenied) as denied:
            self._commit("file", 1, [{**file_row, "path": " "}])
        self.assertEqual(denied.exception.code, "DENIED_VECTOR_MUTATION_FIELD")
        self.assertEqual(denied.exception.fields["field"], "rows[0].path")
        with self.assertRaises(KaizenDenied) as denied:
            self._commit("file", 1, [{**file_row, "line_end": 0}])
        self.assertEqual(denied.exception.fields["field"], "rows[0].line_end")
        self.assertEqual(self._count("SELECT COUNT(*) FROM code_vector_test_embeds"), 3)

    def test_release_build_returns_the_control_to_idle(self):
        self.assertEqual(self._prepare(self._plan("file", 1, "file-drifted", "building"),
                                       self._plan("chunk", 2, "chunk-drifted", "failed"))["status"],
                         "OK")
        with mock.patch.object(profiles.status_projection, "project", return_value=True) as project:
            profiles.release_build()
        self.assertEqual(project.call_count, 1)
        self.assertEqual(self._control(), ("idle", None, None, None))
        self.assertEqual(self._profile("file", 1)[-2], "building")
        with self.assertRaises(KaizenDenied) as denied:
            self._commit("file", 1, [{"path": "a.py", "line_start": 1,
                                      "line_end": 3, "vector": VECTOR}])
        self.assertEqual(denied.exception.fields["precondition"], "build_fence")

    def test_help_describes_optional_selection_and_chunk_batches(self):
        text = " ".join(help_text.render_leaf("manage", "vector", "rebuild").split())
        self.assertIn("optional", text)
        self.assertIn("chunk", text)
        self.assertNotIn("at most 4", text)
        self.assertNotIn("code_vector_test_embeds", text)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "platform",
    "subjects": [
        "kaizen_components.code_vectors.generation",
        "kaizen_components.code_vectors.generation_files",
        "kaizen_components.code_vectors.profiles",
        "kaizen_components.denials",
        "kaizen_components.paths",
        "kaizen_components.savmi.help_text",
        "kaizen_components.vector_funnel",
        "kaizen_components.vector_store",
    ],
    "effect": "database",
}



if __name__ == "__main__":
    unittest.main()
