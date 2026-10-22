"""Focused checks for profile pruning: a retired profile's payload and status rows go and nothing
else does, the active profile is refused, the reconcile leg honours the operator's switch and
defers under a promotion in flight, and a rebuild's selection sees the pruned rows as missing."""

from __future__ import annotations

import json
import shutil
import unittest
from datetime import datetime, timezone
from unittest import mock

from kaizen_components import configuration_settings, paths, vector_store
from kaizen_components.code_vectors import maintenance
from kaizen_components.denials import KaizenDenied
from kaizen_components.vector_funnel import FunnelService, MUTATION_SCHEMA_VERSION

VECTOR = json.dumps([0.5] * 4096, separators=(",", ":"))
STAMP = "2026-09-09T02:00:00+00:00"
PROFILES = {
    # scope: (key, profile id, state, payload owner ids)
    "file": ((1, "file-active", "active", (1, 2)), (2, "file-retired", "retired", (1, 2)),
             (3, "file-failed", "failed", (3,)), (4, "file-building", "building", (4,))),
    "chunk": ((1, "chunk-active", "active", (10, 11)), (2, "chunk-retired", "retired", (10,))),
}


class ProfilePruneChecks(unittest.TestCase):
    def setUp(self):
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M")
        self.base = paths.WORK_ROOT / f"{stamp}_vector_prune_test_run"
        self.base.mkdir(parents=True, exist_ok=True)
        self.service = FunnelService("code-vectors", "code", self.base / "shard.db")
        self.addCleanup(self._close)
        for scope, rows in PROFILES.items():
            owner = "file_id" if scope == "file" else "chunk_id"
            for key, profile_id, state, ids in rows:
                self.service.conn.execute(
                    f"INSERT INTO code_vector_{scope}_profiles (profile_key,profile_id,generator_id,"
                    "generator_revision,dimensions,storage_type,context_policy,distance_metric,"
                    "generator_config_json,profile_sha256,state,expected_vector_count,"
                    "committed_vector_count,failure_code,created_at,updated_at) VALUES "
                    "(?,?,'generator','revision',4096,'float32','policy','cosine','{}',?,?,?,?,?,?,?)",
                    (key, profile_id, f"{key:064x}", state, len(ids), len(ids),
                     "SMOKE" if state == "failed" else None, STAMP, STAMP))
                for owner_id in ids:
                    self.service.conn.execute(
                        f"INSERT INTO code_vector_{scope}_f32 (profile_key,{owner},vector) "
                        "VALUES (?,?,vector32(?))", (key, owner_id, VECTOR))
                    if scope == "file":
                        self.service.conn.execute(
                            "INSERT INTO code_vector_file_status (profile_key,file_id,source_sha256,"
                            "token_count,context_limit,state,reason_code,last_checked) "
                            "VALUES (?,?,?,10,100,'ready',NULL,?)", (key, owner_id, "a" * 64, STAMP))
        for patch in (
            mock.patch.object(vector_store, "request", side_effect=self._request),
            mock.patch.object(maintenance.status_projection, "project", return_value=True),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def _close(self):
        self.service.close()
        shutil.rmtree(self.base, True)

    def _request(self, corpus_id, op, args=None):
        return self.service.handle({"op": op, "args": args or {}})

    def prune(self, scope, profile_key):
        return self.service.handle({"op": "vector/profile-prune", "args": {
            "schema": MUTATION_SCHEMA_VERSION, "scope": scope, "profile_key": profile_key,
            "checked_at": STAMP}})

    def count(self, table, key):
        return self.service.conn.execute(
            f"SELECT COUNT(*) FROM {table} WHERE profile_key=?", (key,)).fetchone()[0]

    def profile(self, scope, key):
        row = self.service.conn.execute(
            f"SELECT state,committed_vector_count,payload_pruned_at FROM code_vector_{scope}_profiles "
            "WHERE profile_key=?", (key,)).fetchone()
        return {"state": row[0], "committed": row[1], "pruned_at": row[2]}

    def owners(self, scope, key):
        return {owner_id for page in vector_store.iter_shard_id_pages(
            "code-vectors", scope=scope, profile_key=key) for owner_id in page}

    def assert_untouched(self, scope, key, rows):
        self.assertEqual(self.count(f"code_vector_{scope}_f32", key), rows)
        if scope == "file":
            self.assertEqual(self.count("code_vector_file_status", key), rows)
        self.assertEqual(self.profile(scope, key)["committed"], rows)
        self.assertIsNone(self.profile(scope, key)["pruned_at"])

    def test_a_retired_profile_loses_its_rows_and_nothing_else(self):
        answer = self.prune("file", 2)
        self.assertEqual(answer["status"], "OK")
        self.assertEqual(answer["profile_id"], "file-retired")
        self.assertEqual(answer["state"], "retired")
        self.assertEqual(answer["payload_rows_removed"], 2)
        self.assertEqual(answer["status_rows_removed"], 2)
        self.assertEqual(self.count("code_vector_file_f32", 2), 0)
        self.assertEqual(self.count("code_vector_file_status", 2), 0)
        self.assertEqual(self.profile("file", 2),
                         {"state": "retired", "committed": 0, "pruned_at": STAMP})
        self.assert_untouched("file", 1, 2)
        self.assert_untouched("file", 3, 1)
        self.assert_untouched("file", 4, 1)
        self.assert_untouched("chunk", 1, 2)
        self.assert_untouched("chunk", 2, 1)

    def test_the_active_profile_is_refused(self):
        for scope in ("file", "chunk"):
            answer = self.prune(scope, 1)
            self.assertEqual(answer["status"], "DENIED")
            self.assertEqual(answer["code"], "DENIED_VECTOR_PRUNE_ACTIVE_PROFILE")
            self.assertEqual(answer["scope"], scope)
            self.assertEqual(answer["profile_id"], f"{scope}-active")
            self.assertIn("required_action", answer)
            self.assert_untouched(scope, 1, 2)

    def test_an_absent_profile_is_a_precondition_miss(self):
        answer = self.prune("file", 99)
        self.assertEqual(answer["status"], "DENIED")
        self.assertEqual(answer["code"], "DENIED_VECTOR_PRECONDITION")
        self.assertEqual(answer["precondition"], "profile_present")

    def test_the_reconcile_leg_honours_the_switch(self):
        with mock.patch.object(configuration_settings, "boolean", return_value=False):
            record = maintenance.prune_dormant_profiles(checked_at=STAMP)
        self.assertEqual(record, {"enabled": False, "state": "off", "pruned": []})
        self.assert_untouched("file", 2, 2)
        with mock.patch.object(configuration_settings, "boolean", return_value=True):
            record = maintenance.prune_dormant_profiles(checked_at=STAMP)
            again = maintenance.prune_dormant_profiles(checked_at=STAMP)
        self.assertEqual(record["state"], "swept")
        self.assertEqual([(entry["scope"], entry["profile_id"]) for entry in record["pruned"]],
                         [("file", "file-retired"), ("file", "file-failed"),
                          ("chunk", "chunk-retired")])
        self.assertEqual(self.count("code_vector_file_f32", 2), 0)
        self.assertEqual(self.count("code_vector_file_f32", 3), 0)
        self.assertEqual(self.count("code_vector_file_status", 3), 0)
        self.assertEqual(self.count("code_vector_chunk_f32", 2), 0)
        self.assertEqual(self.profile("file", 3)["state"], "failed")
        self.assert_untouched("file", 1, 2)
        self.assert_untouched("file", 4, 1)
        self.assert_untouched("chunk", 1, 2)
        self.assertEqual(again["pruned"], [])

    def test_the_reconcile_leg_defers_under_a_promotion(self):
        self.service.conn.execute(
            "UPDATE code_vector_build_control SET state='smoke_testing',file_profile_key=1,"
            "chunk_profile_key=1,fenced_inventory_revision=1,lease_token='lease',started_at=?,"
            "heartbeat_at=?,lease_expires_at=?,updated_at=? WHERE control_id=1",
            (STAMP, STAMP, STAMP, STAMP))
        with mock.patch.object(configuration_settings, "boolean", return_value=True):
            record = maintenance.prune_dormant_profiles(checked_at=STAMP)
        self.assertEqual(record["state"], "deferred")
        self.assertEqual(record["control_state"], "smoke_testing")
        self.assertEqual(record["pruned"], [])
        self.assert_untouched("file", 2, 2)

    def test_prune_profile_resolves_a_name_and_lists_the_known_ones(self):
        answer = maintenance.prune_profile("chunk-retired")
        self.assertEqual(answer["status"], "OK")
        self.assertEqual((answer["scope"], answer["payload_rows_removed"]), ("chunk", 1))
        with self.assertRaises(KaizenDenied) as denied:
            maintenance.prune_profile("no-such-profile")
        self.assertEqual(denied.exception.code, "DENIED_CODE_VECTOR_PROFILE_UNKNOWN")
        self.assertEqual(denied.exception.fields["known_profiles"], {
            "file": ["file-active", "file-retired", "file-failed", "file-building"],
            "chunk": ["chunk-active", "chunk-retired"]})
        with self.assertRaises(KaizenDenied) as denied:
            maintenance.prune_profile("file-active")
        self.assertEqual(denied.exception.code, "DENIED_VECTOR_PRUNE_ACTIVE_PROFILE")

    def test_a_rebuild_selection_sees_pruned_rows_as_missing(self):
        self.assertEqual(self.owners("file", 2), {1, 2})
        self.prune("file", 2)
        self.assertEqual(self.owners("file", 2), set())
        self.assertEqual(self.owners("file", 1), {1, 2})


KAIZEN_TEST_DECLARATIONS = {
    "lane": "platform",
    "subjects": [
        "kaizen_components.code_vectors.maintenance",
        "kaizen_components.configuration_settings",
        "kaizen_components.denials",
        "kaizen_components.paths",
        "kaizen_components.vector_funnel",
        "kaizen_components.vector_store",
    ],
    "effect": "database",
}



if __name__ == "__main__":
    unittest.main()
