"""Native Windows CLI children join the campaign database as controller rows bound to their launch, and can
relaunch."""

from __future__ import annotations

import ctypes
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

from tests.reprose import campaign_fixture
from kaizen_components import process_identity
from kaizen_components.reprose_engine.controllers import launcher, launcher_binding, launcher_rollback
from kaizen_components.reprose_engine.database import controllers as controller_rows, tasks


ROOT = Path(__file__).resolve().parents[2]

# Only external model decisions and the heartbeat interval are replaced in each real
# CLI child. Launcher, journal admission, binding, controller rows, scheduler and
# cleanup execute their production code. The fake decision asks for an ordinary stop
# through the campaign database, keeping this launch regression independent of
# provider credentials and usage. The refusal fixtures replace the preflight or the
# join's worker budget answer.
CHILD_BOOTSTRAP = '''from dataclasses import replace
from pathlib import Path
import json
import os
import time
from kaizen_components.reprose_engine import settings as engine_settings

_load_settings = engine_settings.load_settings

def _quick_heartbeat(*args, **kwargs):
    return replace(_load_settings(*args, **kwargs), heartbeat_seconds=0.1)

engine_settings.load_settings = _quick_heartbeat

from kaizen_components.reprose_engine.database import controllers as controller_rows
from kaizen_components.reprose_engine.monitor import controller_supervision

fixture = Path(os.environ["REPROSE_STARTUP_FIXTURE"])

class FixtureController:
    active_calls = 0
    last_call_id = "fixture-admission"
    unrecorded_call = None
    cleanup_proven = True

    def __init__(self, root, *, controller_id, **kwargs):
        self.root, self.controller_id = root, controller_id

    def decide(self, stage, facts):
        assert stage == "admission", stage
        journals = list((self.root / "process" / "controllers").glob("launcher-recovery-*.json"))
        assert len(journals) == 1, journals
        journal = journals[0]
        snapshot = json.loads(journal.read_bytes())
        (fixture / ("admission-" + self.controller_id + ".json")).write_text(json.dumps({
            "controller_id": self.controller_id, "journal_complete": bool(snapshot.get("launch_complete_at")),
        }), encoding="utf-8")
        deadline = time.monotonic() + 15
        while not snapshot.get("launch_complete_at"):
            assert time.monotonic() < deadline, "parent never completed activation"
            time.sleep(0.05)
            snapshot = json.loads(journal.read_bytes())
        # The stop request reaches this controller through its heartbeat. Once two heartbeats follow the request,
        # the first has parked the stop and drained the controller, so no worker claims a file.
        controller_rows.request_stop(controller_id=self.controller_id, reason="native launch fixture")
        beats, seen = 0, controller_rows.get(self.controller_id)["heartbeat_at"]
        deadline = time.monotonic() + 15
        while beats < 2:
            assert time.monotonic() < deadline, "the heartbeat never followed the stop request"
            time.sleep(0.05)
            current = controller_rows.get(self.controller_id)["heartbeat_at"]
            beats, seen = beats + (current != seen), current
        return {"action": "continue", "reason": "native launch fixture"}

    def cancel(self):
        pass

    def close(self):
        pass

controller_supervision.make_provider_controller = FixtureController

refusal_mode = os.environ.get("REPROSE_STARTUP_REFUSAL")
launch_index = os.environ.get("REPROSE_CONTROLLER_LAUNCH", "").split(":")[1:2]
if refusal_mode == "1" or refusal_mode == "first" and launch_index == ["1"]:
    from kaizen_components.manage import engine_launch_service
    def refuse(leaf, campaign_file):
        raise engine_launch_service._engine_deny(
            leaf, "DENIED_ENGINE_CAMPAIGN", "native fixture preflight refusal",
            "resolve the fixture preflight refusal before launching",
        )
    engine_launch_service._preflight = refuse

if os.environ.get("REPROSE_BUDGET_REFUSAL") == "1":
    def refuse_join(*args, **kwargs):
        raise controller_rows.BudgetDenied("native fixture budget refusal", {
            "budget": 1, "requested": 1, "held": 1, "available": 0, "holders": [],
        })
    controller_rows.join = refuse_join
'''


@unittest.skipUnless(os.name == "nt", "Windows detached CLI controller startup")
class BackgroundStartupTests(unittest.TestCase):
    def setUp(self):
        parent = Path(os.environ["KAIZEN_TEST_FIXTURE_ROOT"])
        parent.mkdir(parents=True, exist_ok=True)
        temporary = tempfile.TemporaryDirectory(prefix="background startup ", dir=parent)
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        source = self.root / "source"
        source.mkdir()
        (source / "guide.md").write_text("# Guide\n\nThe widget retains its value.\n", encoding="utf-8")
        pair, _ = campaign_fixture.initialize(self, self.root, source, authoring_mode="span")
        self.campaign_id = pair.campaign_id
        self.campaign_root = pair.work_folder
        self.campaign = pair.campaign_folder / "campaign.json"
        self.directory = self.campaign_root / "process" / "controllers"
        bootstrap = self.root / "bootstrap"
        bootstrap.mkdir()
        (bootstrap / "sitecustomize.py").write_text(CHILD_BOOTSTRAP + campaign_fixture.child_anchors(self.root),
                                                    encoding="utf-8")
        environment = patch.dict(os.environ, {
            "PYTHONPATH": os.pathsep.join((str(bootstrap), str(ROOT), os.environ.get("PYTHONPATH", ""))),
            "PYTHONDONTWRITEBYTECODE": "1", "PYTHONIOENCODING": "utf-8",
            "REPROSE_STARTUP_FIXTURE": str(self.root),
        })
        environment.start()
        self.addCleanup(environment.stop)
        self.started = []
        self.addCleanup(self.cleanup_native)

    def cleanup_native(self):
        for row in self.started:
            try:
                row.process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                pass
        pending = [row for row in self.started if row.process.poll() is None]
        if pending:
            launcher_rollback._rollback_started(pending)
        for row in self.started:
            self.assertIsNotNone(row.process.poll(), f"fixture process still active: {row.pid}")
            self.assert_exited(row.pid)

    def assert_exited(self, pid):
        api = ctypes.WinDLL("kernel32", use_last_error=True)
        api.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
        api.OpenProcess.restype = ctypes.c_void_p
        api.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        api.WaitForSingleObject.restype = ctypes.c_uint32
        api.CloseHandle.argtypes = [ctypes.c_void_p]
        api.CloseHandle.restype = ctypes.c_int
        handle = api.OpenProcess(0x00100000, 0, pid)
        if not handle:
            self.assertEqual(ctypes.get_last_error(), 87, f"cannot inspect fixture pid {pid}")
            return
        try:
            self.assertEqual(api.WaitForSingleObject(handle, 5000), 0, f"fixture pid {pid} is active")
        finally:
            self.assertTrue(api.CloseHandle(handle))

    def assert_nothing_claimed(self):
        self.assertEqual([(task.state, task.claimed_at) for task in tasks.listing(self.campaign_id)],
                         [("ready", None)])

    def assert_stopped_cleanly(self, row):
        self.assertEqual((row["state"], row["stop_reason"]), ("ended", "stop-requested"))
        self.assert_exited(row["process_identity"]["pid"])
        self.assertTrue(row["supervisor"]["settings_applied"])
        self.assertTrue(row["supervisor"]["closed"])

    def launch_pair(self, *, outcomes=("success", "success")):
        original = launcher._spawn

        def retain(*args, **kwargs):
            controller = original(*args, **kwargs)
            self.started.append(controller)
            return controller

        with patch.object(launcher, "_spawn", side_effect=retain):
            rows = launcher.launch(self.campaign, controllers=2, workers=1,
                                   provider="claude", stagger=2, max_files=1)
        codes = [controller.process.wait(timeout=45) for controller in self.started[-2:]]
        for row, code, controller, outcome in zip(rows, codes, self.started[-2:], outcomes):
            self.assertEqual(Path(row["command"][1]), ROOT / "kaizen.py")
            self.assertNotIn("--background", row["command"])
            console = Path(row["log"]).read_text(encoding="utf-8")
            self.assertNotIn("DENIED_ENGINE_LAUNCH", console, console)
            # A retained Popen handle keeps its dead redirector object addressable.
            controller.process._handle.Close()
            if outcome != "success":
                self.assertNotEqual(code, 0, console)
                lines = console.splitlines()
                self.assertEqual(len(lines), 3, console)
                event = json.loads(lines[0])
                if outcome == "preflight":
                    self.assertEqual(event["event"], "controller-startup-refused")
                    self.assertTrue(event["before_cooperative_join"])
                    self.assertIn("DENIED_ENGINE_CAMPAIGN", lines[1])
                else:
                    self.assertEqual(outcome, "budget")
                    self.assertEqual(event["event"], "controller-end")
                    self.assertTrue(event["before_controller_creation"])
                    self.assertEqual(event.get("files_claimed", 0), 0)
                    self.assertEqual(event["stop_reason"], "lane-budget")
                    self.assertIn("DENIED_ENGINE_LANE_BUDGET", lines[1])
                self.assertEqual(event["launcher_binding"]["root_identity"]["pid"], row["pid"])
                self.assert_exited(event["launcher_binding"]["controller_identity"]["pid"])
                continue
            self.assertEqual(code, 0, console)
            events = [json.loads(line) for line in console.splitlines() if line.startswith('{"')]
            self.assertTrue(any(event.get("event") == "controller-start" for event in events), console)
            end = next(event for event in events if event.get("event") == "controller-end")
            self.assertEqual(end["stop_reason"], "stop-requested", console)
            self.assertEqual(end.get("files_claimed", 0), 0, console)
        return rows

    def test_two_staggered_cli_children_finish_and_relaunch(self):
        first = self.launch_pair()
        journals = list(self.directory.glob("launcher-recovery-*.json"))
        self.assertEqual(len(journals), 1)
        before = journals[0].read_bytes()
        journal = json.loads(before)
        admissions = [json.loads(path.read_bytes()) for path in self.root.glob("admission-*.json")]
        self.assertEqual(len(admissions), 2)
        self.assertTrue(all(row["journal_complete"] for row in admissions), admissions)
        rows = controller_rows.listing(self.campaign_id)
        for entry in journal["controllers"]:
            matched = [row for row in rows if launcher_binding.matches(
                row["launcher_binding"], journal["launch_id"], entry, row["process_identity"])]
            self.assertEqual(len(matched), 1, entry)
            row = matched[0]
            self.assertEqual(row["launcher_binding"]["relationship"], "parent")
            self.assertNotEqual(row["process_identity"]["pid"], entry["pid"])
            self.assert_stopped_cleanly(row)
        second = self.launch_pair()
        rows = controller_rows.listing(self.campaign_id)
        self.assertEqual(len(rows), 4)
        for row in rows:
            self.assert_stopped_cleanly(row)
        self.assertTrue(set(row["log"] for row in first).isdisjoint(row["log"] for row in second))
        self.assertFalse(journals[0].exists())
        receipt = json.loads((self.directory / "launcher-receipts" / journals[0].name).read_bytes())
        self.assertEqual(receipt["source"], journal)
        self.assertEqual(receipt["terminal"]["proof"]["kind"], "windows-contained-launch")
        launcher.reconcile_launches(self.campaign)
        self.assertEqual(list(self.directory.glob("launcher-recovery-*.json")), [])
        self.assertEqual(len(list((self.directory / "launcher-receipts").glob("*.json"))), 2)
        self.assert_nothing_claimed()

    def test_refused_cli_children_record_bound_evidence_and_recover(self):
        with patch.dict(os.environ, {"REPROSE_STARTUP_REFUSAL": "1"}):
            self.launch_pair(outcomes=("preflight", "preflight"))
        self.assertEqual(list(self.root.glob("admission-*.json")), [])
        self.assertEqual(controller_rows.listing(self.campaign_id), [])
        self.assert_nothing_claimed()
        self.check_and_reconcile("windows-contained-launch")

    def check_and_reconcile(self, proof_kind):
        journals = list(self.directory.glob("launcher-recovery-*.json"))
        self.assertEqual(len(journals), 1)
        before = journals[0].read_bytes()
        for row in json.loads(before)["controllers"]:
            deadline = time.monotonic() + 5
            while True:
                observed = process_identity.capture_identity(row["pid"])
                if observed.get("reason") == "exited" or time.monotonic() >= deadline:
                    break
                time.sleep(0.05)
            self.assertEqual(observed.get("reason"), "exited", observed)
        launcher.check_recovery(self.campaign)
        self.assertEqual(journals[0].read_bytes(), before)
        self.assertFalse((self.directory / "launcher-receipts").exists())
        launcher.reconcile_launches(self.campaign)
        self.assertFalse(journals[0].exists())
        receipt = json.loads((self.directory / "launcher-receipts" / journals[0].name).read_bytes())
        self.assertEqual(receipt["source"], json.loads(before))
        self.assertEqual(receipt["terminal"]["proof"]["kind"], proof_kind)
        self.assertEqual(list(self.directory.glob("launcher-recovery-*.json")), [])

    def test_mixed_refusal_and_ready_children_recover_one_journal(self):
        with patch.dict(os.environ, {"REPROSE_STARTUP_REFUSAL": "first"}):
            self.launch_pair(outcomes=("preflight", "success"))
        self.assertEqual(len(list(self.root.glob("admission-*.json"))), 1)
        [row] = controller_rows.listing(self.campaign_id)
        self.assert_stopped_cleanly(row)
        self.assert_nothing_claimed()
        self.check_and_reconcile("windows-contained-launch")

    def test_worker_budget_refusals_recover_without_controller_creation(self):
        with patch.dict(os.environ, {"REPROSE_BUDGET_REFUSAL": "1"}):
            self.launch_pair(outcomes=("budget", "budget"))
        self.assertEqual(list(self.root.glob("admission-*.json")), [])
        self.assertEqual(controller_rows.listing(self.campaign_id), [])
        self.assert_nothing_claimed()
        self.check_and_reconcile("windows-contained-launch")


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "subprocess",
    "subjects": [
        "kaizen_components.process_identity",
        "kaizen_components.reprose_engine.controllers.launcher",
        "kaizen_components.reprose_engine.controllers.launcher_rollback",
        "kaizen_components.reprose_engine.controllers.launcher_binding",
        "kaizen_components.reprose_engine.controllers.cooperative_loop",
    ],
}


if __name__ == "__main__":
    unittest.main()
