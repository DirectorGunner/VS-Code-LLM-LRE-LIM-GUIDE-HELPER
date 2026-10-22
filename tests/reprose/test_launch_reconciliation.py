"""Launch previews and repeatable receipt recovery preserve exact ownership evidence, and a launched process is adopted
by the controller row it joined."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tests.reprose import campaign_fixture, test_settings
from kaizen_components import paths
from kaizen_components.reprose_engine.controllers import launcher_reconciliation as reconciliation
from kaizen_components.reprose_engine.controllers import launcher_recovery as recovery
from kaizen_components.reprose_engine.database import campaigns as campaign_rows, controllers as controller_rows

CAMPAIGN = "202609100604_launch_reconciliation_fixture"


def identity(pid):
    return {"state": "ok", "pid": pid, "creation_time_100ns": 134334938970000000 + pid,
            "image_path": "D:\\Python\\python.exe"}


class LaunchReconciliationTests(unittest.TestCase):
    def setUp(self):
        base = test_settings.WORK_ROOT
        existed = base.exists()
        base.mkdir(parents=True, exist_ok=True)
        if not existed:
            self.addCleanup(base.rmdir)
        temporary = tempfile.TemporaryDirectory(dir=base)
        self.addCleanup(temporary.cleanup)
        _campaigns, work = campaign_fixture.anchor_campaigns(self, temporary.name)
        campaign_rows.register(CAMPAIGN, "launch_reconciliation_fixture", "fixture", None, [(0, "guide.md", None)])
        self.root = work / CAMPAIGN
        self.directory = self.root / "process/controllers"
        self.journal = recovery.LaunchJournal.create(self.directory, "fixture", windows=True,
                                                     creator_identity=identity(101))
        self.journal.prepare_controller(1, self.directory / "console.log", activated=True)
        self.journal.record_process(1, {"pid": 202, "birth_identity": identity(202)})
        self.journal.record_launch_complete()
        self.raw = self.journal.path.read_bytes()
        self.receipt = self.directory / "launcher-receipts" / self.journal.path.name

    @staticmethod
    def join_controller(process_identity=None):
        return controller_rows.join("codex-202", CAMPAIGN, harness="codex", pid=202, workers=1,
                                    process_identity=process_identity or identity(202),
                                    max_total_workers=8, stale_seconds=60.0)

    def inspect(self, *, apply=True):
        reconciliation.reconcile_admission(self.directory, windows=True, read_table=lambda: {},
                                     capture_identity=lambda pid: {"state": "unavailable", "reason": "exited"},
                                     apply=apply)

    def test_preview_valid_adoption_writes_nothing_then_apply_keeps_receipt(self):
        joined = self.join_controller()
        before = {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        rows = controller_rows.listing(CAMPAIGN)
        reconciliation.check_admission(self.directory, windows=True,
                                 read_table=lambda: self.fail("adoption needs no process table"),
                                 capture_identity=lambda pid: self.fail("direct identity already bound"))
        self.assertEqual(before, {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob("*")
                                  if p.is_file()})
        self.assertEqual(controller_rows.listing(CAMPAIGN), rows)
        self.inspect()
        self.assertFalse(self.journal.path.exists())
        receipt = json.loads(self.receipt.read_bytes())
        self.assertEqual(receipt["source_sha256"], hashlib.sha256(self.raw).hexdigest())
        self.assertEqual(receipt["source"], json.loads(self.raw))
        proof = receipt["terminal"]["proof"]
        self.assertEqual(proof["kind"], "controller-adoption")
        self.assertEqual([(item["controller_id"], item["started_at"]) for item in proof["controllers"]],
                         [("codex-202", joined["started_at"])])
        saved = self.receipt.read_bytes()
        self.inspect()
        self.assertEqual(self.receipt.read_bytes(), saved)

    def test_an_ended_controller_row_still_adopts(self):
        self.join_controller()
        controller_rows.end("codex-202", "complete")
        self.inspect()
        self.assertFalse(self.journal.path.exists())
        self.assertEqual(json.loads(self.receipt.read_bytes())["terminal"]["proof"]["kind"], "controller-adoption")

    def test_a_row_of_a_reused_pid_does_not_adopt(self):
        self.join_controller(dict(identity(202), creation_time_100ns=identity(202)["creation_time_100ns"] + 1))
        with self.assertRaisesRegex(recovery.RecoveryAdmissionError, "containment absence is unproven"):
            self.inspect()
        self.assertEqual(self.journal.path.read_bytes(), self.raw)
        self.assertFalse(self.receipt.exists())

    def interrupt_after_receipt(self):
        self.join_controller()
        write = recovery._atomic_write

        def interrupted(path, payload):
            if path == self.journal.path:
                raise OSError("interrupted after receipt was saved")
            return write(path, payload)

        with patch.object(recovery, "_atomic_write", side_effect=interrupted):
            with self.assertRaisesRegex(recovery.RecoveryAdmissionError, "interrupted after receipt"):
                self.inspect()
        self.assertTrue(self.receipt.exists())
        self.assertEqual(self.journal.path.read_bytes(), self.raw)

    def test_receipt_first_interruption_recovers_without_regenerating_proof(self):
        self.interrupt_after_receipt()
        saved = self.receipt.read_bytes()
        self.inspect(apply=False)
        self.assertEqual(self.journal.path.read_bytes(), self.raw)
        self.inspect()
        self.assertFalse(self.journal.path.exists())
        self.assertEqual(self.receipt.read_bytes(), saved)

    def test_receipt_cannot_retire_a_changed_source_journal(self):
        self.interrupt_after_receipt()
        changed = json.loads(self.raw)
        changed["creator"] = identity(999)
        self.journal.path.write_text(json.dumps(changed), encoding="utf-8")
        with self.assertRaisesRegex(recovery.RecoveryAdmissionError, "does not bind"):
            self.inspect()
        self.assertTrue(self.journal.path.exists())

    def test_terminal_write_before_unlink_interruption_recovers(self):
        self.join_controller()
        unlink = Path.unlink

        def interrupted(path, *args, **kwargs):
            if path == self.journal.path:
                raise OSError("interrupted before sentinel retirement")
            return unlink(path, *args, **kwargs)

        with patch.object(Path, "unlink", interrupted):
            with self.assertRaisesRegex(recovery.RecoveryAdmissionError, "interrupted before sentinel"):
                self.inspect()
        terminal = json.loads(self.journal.path.read_bytes())
        self.assertEqual(terminal["status"], "adoption-proven")
        saved = self.receipt.read_bytes()
        self.inspect()
        self.assertFalse(self.journal.path.exists())
        self.assertEqual(self.receipt.read_bytes(), saved)

    def test_preview_refuses_unproven_activated_tree_with_structured_finding(self):
        with self.assertRaises(recovery.RecoveryAdmissionError) as denied:
            self.inspect(apply=False)
        finding = denied.exception.findings[0]
        self.assertEqual(finding["journal"], paths.shown_path(self.journal.path))
        self.assertEqual(finding["pids"], [202])
        self.assertIn("containment absence is unproven", finding["problem"])
        self.assertIn("reconcile automatically", denied.exception.required_action)
        self.assertEqual(self.journal.path.read_bytes(), self.raw)
        self.assertFalse(self.receipt.exists())

    def test_empty_preview_does_not_create_launch_directories_or_locks(self):
        target = self.root / "other/process/controllers"
        reconciliation.check_admission(target, windows=True, read_table=lambda: {}, capture_identity=identity)
        self.assertFalse(target.parent.exists())

    def test_invalid_terminal_receipt_remains_a_blocker(self):
        self.interrupt_after_receipt()
        retained = json.loads(self.receipt.read_bytes())
        retained["terminal"]["proof"]["pids"] = [999]
        self.receipt.write_text(json.dumps(retained), encoding="utf-8")
        with self.assertRaisesRegex(recovery.RecoveryAdmissionError, "proof is invalid"):
            self.inspect()
        self.assertTrue(self.journal.path.exists())


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": ["kaizen_components.reprose_engine.controllers.launcher_recovery",
                 "kaizen_components.reprose_engine.controllers.launcher_reconciliation",
                 "kaizen_components.reprose_engine.controllers.launcher_process"],
}
