"""Startup refusal recovery requires complete no-work evidence and live absence checks."""

import copy
import hashlib
import json
import os
from pathlib import Path
import tempfile
from typing import Any, Callable
import unittest
from unittest.mock import patch

from tests.reprose import campaign_fixture
from kaizen_components.reprose_engine.controllers import launcher_reconciliation as reconciliation
from kaizen_components.reprose_engine.controllers import launcher_recovery as recovery
from kaizen_components import paths
from kaizen_components.reprose_engine.controllers import launcher_refusal as refusal
from kaizen_components.reprose_engine.database import campaigns as campaign_rows, controllers as controller_rows
from tests.reprose.test_launch_reconciliation import identity

CAMPAIGN = "202609240640_launcher_refusal_fixture"


class LauncherRefusalTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(dir=os.environ["KAIZEN_TEST_FIXTURE_ROOT"])
        self.addCleanup(temporary.cleanup)
        _campaigns, work = campaign_fixture.anchor_campaigns(self, temporary.name)
        campaign_rows.register(CAMPAIGN, "launcher_refusal_fixture", "fixture", None, [(0, "guide.md", None)])
        self.root = work / CAMPAIGN
        self.directory = self.root / "process/controllers"
        self.journal = recovery.LaunchJournal.create(
            self.directory, "20260924T064003-" + "a" * 32, windows=True, creator_identity=identity(100))
        for index, pid in enumerate((202, 303), 1):
            log = self.directory / f"controller-{self.journal.payload['launch_id']}-{index}.log"
            self.journal.prepare_controller(index, log, activated=True)
            self.journal.record_process(index, {"pid": pid, "birth_identity": identity(pid),
                                                "launch_token": str(index) * 32})
            reason = ("pid 202 is active" if index == 1
                      else "pid 202 was activated; Windows containment absence is unproven")
            log.write_text(
                f"DENIED_ENGINE_LAUNCH: launcher admission refused by unresolved recovery: "
                f"{paths.shown_path(self.journal.path)} "
                f"(pids: 202,303; {reason})\n{refusal._REQUIRED_ACTION}\n", encoding="utf-8")
        self.journal.record_launch_complete()
        self.payload = self.journal.payload
        self.capture: Callable[[int], Any] = lambda _: {"state": "unavailable", "reason": "exited", "win32_error": 87}
        # Tests replace the table with others, malformed ones among them.
        self.table: Any = {4: (0, "System")}

    def inspect(self):
        return refusal.startup_refusals(self.directory, self.payload,
                                       capture_identity=self.capture, read_table=lambda: self.table)

    def test_exact_self_refusals_preview_then_receipt_retirement(self):
        raw = self.journal.path.read_bytes()
        options: dict[str, Any] = dict(windows=True, capture_identity=self.capture, read_table=lambda: self.table)
        reconciliation.check_admission(self.directory, **options)
        self.assertEqual(raw, self.journal.path.read_bytes())
        reconciliation.reconcile_admission(self.directory, **options)
        self.assertFalse(self.journal.path.exists())
        receipt = json.loads((self.directory / "launcher-receipts" / self.journal.path.name).read_bytes())
        self.assertEqual(receipt["source_sha256"], hashlib.sha256(raw).hexdigest())
        self.assertEqual(receipt["terminal"]["proof"]["kind"], "startup-refusal")
        self.assertEqual(len(receipt["terminal"]["proof"]["controllers"]), 2)

    def test_active_inaccessible_or_reused_root_blocks(self):
        for observation in (identity(202), {"state": "unavailable", "reason": "access_denied"}, {}, None):
            with self.subTest(observation=observation):
                self.capture = lambda _, value=observation: value
                self.assertIsNone(self.inspect())

    def test_root_or_descendant_in_process_table_blocks(self):
        for table in ({}, {202: (0, "python.exe")}, {999: (202, "python.exe")},
                      {999: (303, "python.exe"), 998: (999, "runner.exe")}):
            with self.subTest(table=table):
                self.table = table
                self.assertIsNone(self.inspect())

    def test_unavailable_process_table_blocks(self):
        with patch.object(refusal, "_descendants", side_effect=OSError("inspection unavailable")):
            self.assertIsNone(self.inspect())

    def test_incomplete_launch_or_missing_token_blocks(self):
        original = copy.deepcopy(self.payload)
        for key in ("launch_complete_at", "launch_id"):
            self.payload = copy.deepcopy(original)
            self.payload.pop(key)
            self.assertIsNone(self.inspect())
        self.payload = copy.deepcopy(original)
        self.payload["controllers"][0].pop("launch_token")
        self.assertIsNone(self.inspect())

    def test_extra_work_events_or_unrelated_denial_blocks(self):
        log = Path(self.payload["controllers"][0]["log_path"])
        original = log.read_text(encoding="utf-8")
        for changed in (original + '{"event":"controller-start"}\n', "noise\n" + original,
                        original.replace(paths.shown_path(self.journal.path), "other.json"),
                        original.replace("202,303", "202"), original.replace("is active", "birth identity mismatched")):
            log.write_text(changed, encoding="utf-8")
            self.assertIsNone(self.inspect())

    def test_duplicate_tokens_or_wrong_log_path_blocks(self):
        self.payload["controllers"][1]["launch_token"] = self.payload["controllers"][0]["launch_token"]
        self.assertIsNone(self.inspect())
        self.payload["controllers"][1]["launch_token"] = "2" * 32
        self.payload["controllers"][1]["log_path"] = self.payload["controllers"][0]["log_path"]
        self.assertIsNone(self.inspect())

    def test_duplicate_file_identity_and_oversized_logs_block(self):
        read = refusal._read
        with patch.object(refusal, "_read", side_effect=lambda *args: (read(*args)[0], (1, 1))):
            self.assertIsNone(self.inspect())
        Path(self.payload["controllers"][0]["log_path"]).write_bytes(b"x" * (refusal.MAX_CONSOLE_BYTES + 1))
        self.assertIsNone(self.inspect())

    def publish_bound_refusal(self):
        row = self.payload["controllers"][0]
        binding = {"launch_id": self.payload["launch_id"], "index": row["index"], "token": row["launch_token"],
                   "root_identity": row["birth_identity"], "controller_identity": identity(404),
                   "relationship": "parent"}
        event = {"event": "controller-startup-refused", "before_cooperative_join": True,
                 "launcher_binding": binding, "error_type": "CliError", "message": "campaign paused"}
        Path(row["log_path"]).write_text(
            json.dumps(event) + "\nDENIED_ENGINE_CAMPAIGN: paused\nrequired_action: inspect\n", encoding="utf-8")
        return event

    def test_bound_preflight_refusal_requires_both_native_exits(self):
        self.publish_bound_refusal()
        refusals = self.inspect()
        assert refusals is not None
        self.assertEqual(refusals[0]["refusal"]["kind"], "bound-startup-refused")
        self.capture = lambda pid: identity(pid) if pid == 404 else {"state": "unavailable", "reason": "exited"}
        self.assertIsNone(self.inspect())

    def test_bound_refusal_wrong_token_or_started_work_blocks(self):
        event = self.publish_bound_refusal()
        event["launcher_binding"]["token"] = "f" * 32
        Path(self.payload["controllers"][0]["log_path"]).write_text(json.dumps(event), encoding="utf-8")
        self.assertIsNone(self.inspect())
        event = self.publish_bound_refusal()
        event["before_cooperative_join"] = False
        Path(self.payload["controllers"][0]["log_path"]).write_text(json.dumps(event), encoding="utf-8")
        self.assertIsNone(self.inspect())

    def test_console_repeating_a_key_or_holding_a_non_finite_number_is_no_refusal(self):
        event = self.publish_bound_refusal()
        self.assertIsNotNone(self.inspect())
        path = Path(self.payload["controllers"][0]["log_path"])
        first, rest = json.dumps(event), "\nDENIED_ENGINE_CAMPAIGN: paused\nrequired_action: inspect\n"
        for changed in (first[:-1] + ', "error_type": "CliError"}', first[:-1] + ', "elapsed": NaN}'):
            with self.subTest(changed=changed[-30:]):
                path.write_text(changed + rest, encoding="utf-8")
                self.assertIsNone(self.inspect())

    def test_tampered_saved_evidence_rejected(self):
        evidence = self.inspect()
        assert evidence is not None
        self.assertIsNone(refusal.refusal_proof_problem(self.directory, self.payload, evidence))
        for key, value in (("log_sha256", "0" * 64), ("pid", 999), ("process_table_absent", False),
                           ("root_observation", {"state": "unavailable", "reason": "access_denied"})):
            changed = copy.deepcopy(evidence)
            changed[0][key] = value
            self.assertIsNotNone(refusal.refusal_proof_problem(self.directory, self.payload, changed))

    def join_runtime(self):
        """The second launched process handed its ownership to the controller row its child joined."""

        row = self.payload["controllers"][1]
        current = identity(505)
        binding = {"launch_id": self.payload["launch_id"], "index": row["index"], "token": row["launch_token"],
                   "root_identity": row["birth_identity"], "controller_identity": current, "relationship": "parent"}
        controller_rows.join("codex-505", CAMPAIGN, harness="codex", pid=505, workers=1, process_identity=current,
                             launcher_binding=binding, max_total_workers=8, stale_seconds=60.0)
        Path(row["log_path"]).write_text('{"event":"controller-start"}\n', encoding="utf-8")

    def test_mixed_refusal_and_runtime_handoff_retire_together(self):
        self.join_runtime()
        raw = self.journal.path.read_bytes()
        options: dict[str, Any] = dict(windows=True, capture_identity=self.capture, read_table=lambda: self.table)
        reconciliation.check_admission(self.directory, **options)
        self.assertEqual(self.journal.path.read_bytes(), raw)
        reconciliation.reconcile_admission(self.directory, **options)
        terminal = json.loads((self.directory / "launcher-receipts" / self.journal.path.name).read_bytes())["terminal"]
        self.assertEqual(terminal["proof"]["kind"], "controller-startup-settled")
        evidence = terminal["proof"]["controllers"]
        self.assertIn("refusal", evidence[0])
        self.assertEqual(evidence[1]["adoption"]["controller_id"], "codex-505")
        controllers = self.payload["controllers"]
        self.assertIsNone(reconciliation._terminal_problem(self.journal.path, terminal, controllers, windows=True))
        evidence[0]["refusal"]["process_table_absent"] = False
        self.assertIsNotNone(reconciliation._terminal_problem(self.journal.path, terminal, controllers, windows=True))

    def test_mixed_runtime_and_ambiguous_refusal_remains_blocked(self):
        self.join_runtime()
        with Path(self.payload["controllers"][0]["log_path"]).open("a", encoding="utf-8") as stream:
            stream.write("unexpected extra work\n")
        with self.assertRaises(recovery.RecoveryAdmissionError):
            reconciliation.reconcile_admission(self.directory, windows=True, capture_identity=self.capture,
                                         read_table=lambda: self.table)
        self.assertTrue(self.journal.path.exists())

    def test_bound_budget_refusal_requires_explicit_preconstruction_evidence(self):
        event = self.publish_bound_refusal()
        event.update(event="controller-end", before_controller_creation=True, stop_reason="lane-budget")
        event.pop("before_cooperative_join")
        path = Path(self.payload["controllers"][0]["log_path"])
        for changes, refused in (({}, True), ({"files_claimed": 0}, True), ({"files_claimed": 1}, False),
                                 ({"before_controller_creation": False}, False)):
            with self.subTest(changes=changes):
                path.write_text(json.dumps({**event, **changes}), encoding="utf-8")
                self.assertEqual(self.inspect() is not None, refused)

    def test_receipt_first_interruption_replays_refusal_proof(self):
        write = recovery._atomic_write

        def interrupted(path, payload):
            if path == self.journal.path:
                raise OSError("interrupted after receipt")
            write(path, payload)

        options: dict[str, Any] = dict(windows=True, capture_identity=self.capture, read_table=lambda: self.table)
        with patch.object(recovery, "_atomic_write", side_effect=interrupted):
            with self.assertRaisesRegex(recovery.RecoveryAdmissionError, "interrupted after receipt"):
                reconciliation.reconcile_admission(self.directory, **options)
        reconciliation.reconcile_admission(self.directory, **options)
        self.assertFalse(self.journal.path.exists())


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": ["kaizen_components.reprose_engine.controllers.launcher_refusal",
                 "kaizen_components.reprose_engine.controllers.launcher_history",
                 "kaizen_components.reprose_engine.controllers.launcher_recovery",
                 "kaizen_components.reprose_engine.controllers.launcher_reconciliation"],
}
