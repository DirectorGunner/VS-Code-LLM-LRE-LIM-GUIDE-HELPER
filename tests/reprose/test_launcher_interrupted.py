"""Incomplete launch recovery requires intact startup evidence, native exits, and no controller row or provider call
archive that belongs to the launch."""

from __future__ import annotations

import copy
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import tempfile
from typing import Any, Callable
import unittest
from unittest.mock import patch

from tests.reprose import campaign_fixture
from kaizen_components.reprose_engine.controllers import launcher_interrupted as interrupted
from kaizen_components.reprose_engine.controllers.launcher_history import _filetime
from kaizen_components.reprose_engine.database import campaigns as campaign_rows, controllers as controller_rows
from kaizen_components.reprose_engine.database.connection import DatabaseError
from kaizen_components.reprose_engine.monitor.controller_bounds import ControllerError

CAMPAIGN = "202609240700_interrupted_launch_fixture"


class InterruptedStartupTests(unittest.TestCase):
    def setUp(self):
        base = Path(os.environ["KAIZEN_TEST_FIXTURE_ROOT"])
        base.mkdir(parents=True, exist_ok=True)
        temporary = tempfile.TemporaryDirectory(dir=base)
        self.addCleanup(temporary.cleanup)
        _campaigns, work = campaign_fixture.anchor_campaigns(self, temporary.name)
        campaign_rows.register(CAMPAIGN, "interrupted_launch_fixture", "fixture", None, [(0, "guide.md", None)])
        self.root = work / CAMPAIGN
        self.logs = self.root / "process/controllers"
        self.logs.mkdir(parents=True)
        for parts in interrupted._SURFACES:
            self.root.joinpath(*parts).mkdir(parents=True, exist_ok=True)
        now = datetime.now(timezone.utc)
        self.payload = {
            "schema": "reprose-launcher-recovery/v4", "kind": "reprose-launcher-recovery",
            "platform": "windows", "status": "unresolved", "launch_id": "20260924T070055-" + "a" * 32,
            "created_at": (now - timedelta(seconds=0.5)).isoformat(),
            "creator": self.identity(101, now - timedelta(seconds=1)),
            "controllers": [],
        }
        for index, pid in enumerate((201, 301), 1):
            path = self.logs / f"controller-{self.payload['launch_id']}-{index}.log"
            path.write_bytes(b"")
            self.payload["controllers"].append({"index": index, "pid": pid, "activated": index == 1,
                                               "birth_identity": self.identity(pid, now), "process_group": None,
                                               "launch_token": f"{index:032x}", "log_path": str(path)})
        self.capture: Callable[[int], Any] = lambda _pid: {"state": "unavailable", "reason": "exited",
                                                            "win32_error": 87}
        # Tests replace the table with malformed ones, which the proof refuses.
        self.table: Any = {0: (0, "[System Process]"), 42: (4, "unrelated.exe")}

    @staticmethod
    def identity(pid, stamp):
        return {"state": "ok", "pid": pid, "creation_time_100ns": _filetime(stamp),
                "image_path": str(Path(__file__).anchor + "Python/python.exe")}

    def prove(self):
        return interrupted.interrupted_startup_proof(
            self.root, self.payload, capture_identity=self.capture, process_table=lambda: self.table)

    def reject(self):
        proof, diagnostic = self.prove()
        self.assertIsNone(proof)
        assert isinstance(diagnostic, str), diagnostic
        self.assertTrue(diagnostic)
        return diagnostic

    @staticmethod
    def join(controller_id, pid, binding=None):
        controller_rows.join(controller_id, CAMPAIGN, harness="claude", pid=pid, workers=1, launcher_binding=binding,
                             max_total_workers=8, stale_seconds=60.0)

    def test_activated_and_suspended_empty_launch_settles_without_writes(self):
        before = {str(path): path.read_bytes() for path in self.root.rglob("*") if path.is_file()}
        rows = controller_rows.listing(CAMPAIGN)
        proof, diagnostic = self.prove()
        self.assertIsNone(diagnostic)
        assert proof is not None
        self.assertEqual(proof["kind"], "interrupted-startup-settled")
        self.assertEqual([item["pid"] for item in proof["controllers"]], [201, 301])
        self.assertEqual(proof["runtime_check"]["controllers_checked"], 0)
        self.assertIsNone(interrupted.interrupted_proof_problem(self.root, self.payload, proof))
        self.assertEqual(before, {str(path): path.read_bytes() for path in self.root.rglob("*") if path.is_file()})
        self.assertEqual(controller_rows.listing(CAMPAIGN), rows)

    def test_complete_or_nonwindows_launch_is_ineligible(self):
        for key, value in (("launch_complete_at", self.payload["created_at"]), ("platform", "posix"),
                           ("schema", "reprose-launcher-recovery/v3"), ("status", "unknown"),
                           ("launch_contract", "windows-job")):
            with self.subTest(key=key):
                original = copy.deepcopy(self.payload)
                self.payload[key] = value
                self.reject()
                self.payload = original

    def test_missing_token_or_log_path_binding_is_ineligible(self):
        for key, value in (("launch_token", "bad"), ("log_path", str(self.root / "other.log")),
                           ("index", True), ("activated", 1), ("windows_job", {})):
            with self.subTest(key=key):
                original = copy.deepcopy(self.payload)
                self.payload["controllers"][0][key] = value
                self.reject()
                self.payload = original

    def test_live_creator_or_root_and_pid_reuse_refuse(self):
        for selected in (101, 201, 301):
            self.capture = lambda pid, selected=selected: (
                self.identity(pid, datetime.now(timezone.utc)) if pid == selected
                else {"state": "unavailable", "reason": "exited"})
            self.reject()

    def test_unavailable_identity_is_never_exit(self):
        for value in (None, {}, {"state": "unavailable", "reason": "access_denied"},
                      {"state": "ok", "reason": "exited"}):
            self.capture = lambda _pid, value=value: value
            self.reject()

    def test_process_reader_exception_is_diagnostic_not_absence(self):
        def failure(_pid):
            raise RuntimeError("capture failed")
        self.capture = failure
        self.assertIn("capture failed", self.reject())

    def test_absent_or_invalid_process_snapshot_refuses(self):
        for value in ({}, None, {1: ()}, {True: (2, "bad")}, {1: ("2", "bad")}):
            self.table = value
            self.reject()

    def test_any_root_or_descendant_in_process_snapshot_refuses(self):
        for value in ({201: (101, "python.exe")}, {401: (201, "python.exe")},
                      {401: (101, "python.exe")}, {401: (201, "python.exe"), 402: (401, "provider.exe")}):
            self.table = {42: (4, "unrelated.exe"), **value}
            self.reject()

    def test_missing_console_refuses(self):
        Path(self.payload["controllers"][0]["log_path"]).unlink()
        self.reject()

    def test_nonempty_or_startup_console_refuses(self):
        path = Path(self.payload["controllers"][0]["log_path"])
        for raw in (b" ", b"garbage", b'{"event":"controller-start"}\n'):
            path.write_bytes(raw)
            self.reject()

    def test_guard_or_multi_link_or_shared_identity_refuses(self):
        with patch.object(interrupted, "held_directory_guard", side_effect=ControllerError("redirected")):
            self.reject()
        with patch.object(interrupted, "_read", return_value=(b"", (1, 3))):
            self.reject()
        with patch.object(interrupted, "_read", side_effect=ValueError("multiple links")):
            self.reject()

    def test_modified_empty_console_chronology_refuses(self):
        path = Path(self.payload["controllers"][0]["log_path"])
        future = datetime.now(timezone.utc).timestamp() + 10
        os.utime(path, (future, future))
        self.assertIn("chronology", self.reject())

    def test_controller_row_of_a_launched_process_refuses_even_once_ended(self):
        self.join("claude-201", 201)
        self.assertIn("contradictory launch-owned controller row: claude-201", self.reject())
        controller_rows.end("claude-201", "complete")
        self.assertIn("contradictory launch-owned controller row: claude-201", self.reject())

    def test_controller_row_bound_to_the_launch_refuses(self):
        self.join("claude-999", 999, {"launch_id": self.payload["launch_id"], "index": 1})
        self.assertIn("contradictory launch-owned controller row: claude-999", self.reject())

    def test_controller_row_bound_to_a_launch_token_refuses(self):
        self.join("claude-998", 998, {"token": self.payload["controllers"][1]["launch_token"]})
        self.assertIn("contradictory launch-owned controller row: claude-998", self.reject())

    def test_launch_owned_call_archive_refuses(self):
        binding = {"launch_id": self.payload["launch_id"]}
        for rel, value in (("sessions/claude_code/call.json", {"task_id": "controller:claude-201:startup"}),
                           ("sessions/codex/call.json", {"holder": "codex-301/0"}),
                           ("sessions/codex/call.json", {"launcher_binding": binding})):
            with self.subTest(rel=rel, value=value):
                path = self.root / rel
                path.write_text(json.dumps(value), encoding="utf-8")
                self.assertIn("contradictory launch-owned runtime evidence", self.reject())
                path.unlink()

    def test_unrelated_peer_controller_row_and_call_archive_do_not_block(self):
        self.join("claude-999", 999, {"launch_id": "peer"})
        (self.root / "sessions/claude_code/call-999.json").write_text(
            json.dumps({"holder": "claude-999/0", "task_id": "controller:claude-999:startup"}), encoding="utf-8")
        proof, diagnostic = self.prove()
        self.assertIsNone(diagnostic)
        assert proof is not None
        self.assertEqual((proof["runtime_check"]["controllers_checked"], proof["runtime_check"]["files_checked"]),
                         (1, 1))

    def test_unreadable_campaign_database_refuses(self):
        failure = DatabaseError("campaign database cannot be read")
        with patch.object(interrupted.controller_rows, "listing", side_effect=failure):
            self.assertIn("campaign database cannot be read", self.reject())

    def test_absent_optional_surface_is_recorded_but_disappearing_file_refuses(self):
        (self.root / "sessions/codex").rmdir()
        proof, diagnostic = self.prove()
        self.assertIsNone(diagnostic)
        assert proof is not None
        self.assertIn({"path": "sessions/codex", "state": "absent"}, proof["runtime_check"]["surfaces"])
        target = self.root / "sessions/claude_code/call-999.json"
        target.write_text("{}", encoding="utf-8")
        original = interrupted._read
        def disappearing(guard, name, limit):
            if name == target.name:
                raise FileNotFoundError("evidence disappeared")
            return original(guard, name, limit)
        with patch.object(interrupted, "_read", side_effect=disappearing):
            self.assertIn("evidence disappeared", self.reject())

    def test_corrupt_or_oversized_call_archive_refuses(self):
        path = self.root / "sessions/claude_code/call.json"
        path.write_text("{", encoding="utf-8")
        self.reject()
        path.write_text(json.dumps({"holder": "claude-999/0"}), encoding="utf-8")
        with patch.object(interrupted, "MAX_FILE_BYTES", 1):
            self.reject()

    def test_receipt_survives_sources_removal(self):
        proof, diagnostic = self.prove()
        self.assertIsNone(diagnostic)
        for row in self.payload["controllers"]:
            Path(row["log_path"]).unlink()
        self.assertIsNone(interrupted.interrupted_proof_problem(self.root, self.payload, proof))

    def test_receipt_rejects_changed_observations_or_boundary(self):
        original, diagnostic = self.prove()
        self.assertIsNone(diagnostic)
        assert original is not None
        for key, value in (("startup_boundary", "other"), ("creator_observation", {}),
                           ("process_table_absent", False), ("process_count", 0), ("controllers", []),
                           ("runtime_check", {}), ("launch_id", "other")):
            proof = copy.deepcopy(original)
            proof[key] = value
            self.assertIsNotNone(interrupted.interrupted_proof_problem(self.root, self.payload, proof), key)

    def test_receipt_rejects_changed_runtime_inventory(self):
        original, _ = self.prove()
        assert original is not None
        for key, value in (("surfaces", []), ("bytes_checked", -1), ("files_checked", True),
                           ("controllers_checked", -1), ("inventory_sha256", "bad"), ("matching_evidence", True)):
            proof = copy.deepcopy(original)
            proof["runtime_check"][key] = value
            self.assertIsNotNone(interrupted.interrupted_proof_problem(self.root, self.payload, proof), key)

    def test_receipt_rejects_changed_log_or_identity(self):
        original, _ = self.prove()
        assert original is not None
        for key, value in (("log_bytes", 1), ("file_identity", [0, 0]), ("log_sha256", "bad"),
                           ("root_observation", {}), ("birth_identity", {}), ("log_created_ns", 0)):
            proof = copy.deepcopy(original)
            proof["controllers"][0][key] = value
            self.assertIsNotNone(interrupted.interrupted_proof_problem(self.root, self.payload, proof), key)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": [
        "kaizen_components.reprose_engine.controllers.launcher_history",
        "kaizen_components.reprose_engine.controllers.launcher_interrupted",
        "kaizen_components.reprose_engine.monitor.controller_bounds",
    ],
}


if __name__ == "__main__":
    unittest.main()
