"""Interrupted native launches recover their exact jobs before any campaign work."""

from __future__ import annotations

import ctypes
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from tests.reprose import campaign_fixture
from kaizen_components import process_identity
from kaizen_components.reprose_engine.controllers import launcher, launcher_job
from kaizen_components.reprose_engine.database import controllers as controller_rows, tasks

ROOT = Path(__file__).resolve().parents[2]

# Only external model decisions and the heartbeat interval are replaced in each real CLI child, and the commit gate
# and binding capture are observed or held. The fake decision asks for an ordinary stop through the campaign
# database, so no worker claims a file.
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

from kaizen_components.reprose_engine.controllers import launcher_binding, launcher_transaction
from kaizen_components.reprose_engine.database import controllers as controller_rows
from kaizen_components.reprose_engine.monitor import controller_supervision

fixture = Path(os.environ["REPROSE_INTERRUPTION_FIXTURE"])
original_wait = launcher_transaction.wait_for_commit

def observed_wait(*args):
    (fixture / ("gate-" + str(os.getpid()) + ".json")).write_text("{}", encoding="utf-8")
    return original_wait(*args)

launcher_transaction.wait_for_commit = observed_wait
original_capture = launcher_binding.capture

def held_capture(*args, **kwargs):
    if os.environ.get("REPROSE_INTERRUPTION_HOLD_BINDING") == "1":
        (fixture / ("held-" + str(os.getpid()) + ".json")).write_text("{}", encoding="utf-8")
        deadline = time.monotonic() + 30
        while not (fixture / "release-binding").exists():
            assert time.monotonic() < deadline, "fixture binding hold was not released"
            time.sleep(0.05)
    return original_capture(*args, **kwargs)

launcher_binding.capture = held_capture

class FixtureController:
    active_calls = 0
    last_call_id = "fixture-admission"
    unrecorded_call = None
    cleanup_proven = True

    def __init__(self, root, *, controller_id, **kwargs):
        self.root, self.controller_id = root, controller_id

    def decide(self, stage, facts):
        assert stage == "admission", stage
        identifier = launcher_binding._CAPTURED[1]["launch_id"]
        journal_path = self.root / "process" / "controllers" / ("launcher-recovery-" + identifier + ".json")
        journal = json.loads(journal_path.read_bytes())
        assert journal.get("launch_complete_at"), "model called before launch commit"
        (fixture / ("admission-" + self.controller_id + ".json")).write_text(json.dumps({
            "controller_id": self.controller_id, "launch_id": journal["launch_id"],
        }), encoding="utf-8")
        # The stop request reaches this controller through its heartbeat. Once two heartbeats follow the request,
        # the first has parked the stop and drained the controller, so no worker claims a file.
        controller_rows.request_stop(controller_id=self.controller_id, reason="native interruption fixture")
        beats, seen = 0, controller_rows.get(self.controller_id)["heartbeat_at"]
        deadline = time.monotonic() + 15
        while beats < 2:
            assert time.monotonic() < deadline, "the heartbeat never followed the stop request"
            time.sleep(0.05)
            current = controller_rows.get(self.controller_id)["heartbeat_at"]
            beats, seen = beats + (current != seen), current
        return {"action": "continue", "reason": "native interruption fixture"}

    def cancel(self):
        pass

    def close(self):
        pass

controller_supervision.make_provider_controller = FixtureController
'''

PARENT_HELPER = '''from pathlib import Path
import json
import os
import sys
import time
from kaizen_components import process_identity
from kaizen_components.reprose_engine.controllers import launcher, launcher_process

fixture = Path(os.environ["REPROSE_INTERRUPTION_FIXTURE"])
(fixture / "parent-identity.json").write_text(json.dumps(
    process_identity.capture_identity(os.getpid())), encoding="utf-8")

if sys.argv[2] == "acquisition":
    def stop_after_acquisition(process):
        (fixture / "acquired.json").write_text(json.dumps({"pid": process.pid}), encoding="utf-8")
        while True:
            time.sleep(0.05)
    launcher_process._after_os_acquisition = stop_after_acquisition

launcher.launch(Path(sys.argv[1]), controllers=2, workers=1, provider="codex", stagger=30, max_files=1)
'''


@unittest.skipUnless(os.name == "nt", "Windows atomic detached launch containment")
class BackgroundInterruptionTests(unittest.TestCase):
    def setUp(self):
        parent = Path(os.environ["KAIZEN_TEST_FIXTURE_ROOT"])
        parent.mkdir(parents=True, exist_ok=True)
        temporary = tempfile.TemporaryDirectory(prefix="interrupted launch ", dir=parent)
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
        self.helper = self.root / "interruptible_launcher.py"
        self.helper.write_text(PARENT_HELPER, encoding="utf-8")
        environment = patch.dict(os.environ, {
            "PYTHONPATH": os.pathsep.join((str(bootstrap), str(ROOT), os.environ.get("PYTHONPATH", ""))),
            "PYTHONDONTWRITEBYTECODE": "1", "PYTHONIOENCODING": "utf-8",
            "REPROSE_INTERRUPTION_FIXTURE": str(self.root),
        })
        environment.start()
        self.addCleanup(environment.stop)
        self.processes, self.parent_handles, self.jobs = [], [], set()
        self.api = ctypes.WinDLL("kernel32", use_last_error=True)
        self.api.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
        self.api.OpenProcess.restype = ctypes.c_void_p
        self.api.TerminateProcess.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        self.api.TerminateProcess.restype = ctypes.c_int
        self.api.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        self.api.WaitForSingleObject.restype = ctypes.c_uint32
        self.api.CloseHandle.argtypes = [ctypes.c_void_p]
        self.api.CloseHandle.restype = ctypes.c_int
        self.addCleanup(self.cleanup_native)

    def cleanup_native(self):
        for handle in self.parent_handles:
            try:
                if self.api.WaitForSingleObject(handle, 0) == 258:
                    self.assertTrue(self.api.TerminateProcess(handle, 1))
                    self.assertEqual(self.api.WaitForSingleObject(handle, 5000), 0)
            finally:
                self.assertTrue(self.api.CloseHandle(handle))
        self.parent_handles.clear()
        for path in self.directory.glob("launcher-recovery-*.json"):
            journal = json.loads(path.read_bytes())
            self.jobs.update(row["job_name"] for row in journal["controllers"] if row.get("job_name"))
        for name in self.jobs:
            self.assertEqual(launcher_job.terminate_and_wait(name)["state"], "empty", name)
        for process in self.processes:
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()  # Retained Popen handle, never an unvalidated PID.
                process.wait(timeout=5)
            process._handle.Close()
            self.assertIsNotNone(process.returncode)
        for name in self.jobs:
            self.assertEqual(launcher_job.inspect_name(name)["state"], "empty", name)

    def until(self, predicate, description, timeout=30):
        deadline = time.monotonic() + timeout
        while True:
            result = predicate()
            if result:
                return result
            if time.monotonic() >= deadline:
                console = self.root / "parent-console.log"
                self.fail(f"{description}; parent console: "
                          + (console.read_text(encoding="utf-8") if console.exists() else "absent"))
            time.sleep(0.05)

    @staticmethod
    def read_json(path):
        try:
            return json.loads(path.read_bytes())
        except (FileNotFoundError, json.JSONDecodeError):
            return None

    def start_parent(self, mode):
        with (self.root / "parent-console.log").open("wb") as console:
            process = subprocess.Popen([sys.executable, "-B", str(self.helper), str(self.campaign), mode],
                                       cwd=str(ROOT), env=dict(os.environ), stdin=subprocess.DEVNULL,
                                       stdout=console, stderr=subprocess.STDOUT,
                                       creationflags=subprocess.CREATE_NO_WINDOW)
        self.processes.append(process)
        identity = self.until(lambda: self.read_json(self.root / "parent-identity.json"), "parent identity")
        self.assertEqual(identity["state"], "ok")
        handle = self.api.OpenProcess(0x00100000 | 0x0001 | 0x1000, 0, identity["pid"])
        self.assertTrue(handle, ctypes.get_last_error())
        self.parent_handles.append(handle)
        observed = process_identity.capture_identity(identity["pid"])
        self.assertEqual(observed["creation_time_100ns"], identity["creation_time_100ns"])
        self.assertEqual(observed["image_path"], identity["image_path"])
        return process, handle

    def await_journal(self, mode):
        def ready():
            for path in self.directory.glob("launcher-recovery-*.json"):
                value = self.read_json(path)
                if not value:
                    continue
                rows = value["controllers"]
                if mode == "acquisition":
                    if self.read_json(self.root / "acquired.json"):
                        return path, value
                elif len(rows) == 2 and rows[0].get("activated") is True and rows[1].get("activated") is False:
                    return path, value
            return None
        return self.until(ready, "interruption boundary")

    def assert_nothing_claimed(self):
        self.assertEqual([(task.state, task.claimed_at) for task in tasks.listing(self.campaign_id)],
                         [("ready", None)])

    def assert_no_work(self):
        self.assertEqual(list(self.root.glob("admission-*.json")), [])
        self.assertEqual(controller_rows.listing(self.campaign_id), [])
        self.assert_nothing_claimed()

    def assert_stopped_after_admission(self, count):
        self.assertEqual(len(list(self.root.glob("admission-*.json"))), count)
        self.assertEqual([(row["state"], row["stop_reason"]) for row in controller_rows.listing(self.campaign_id)],
                         [("ended", "stop-requested")] * count)
        self.assert_nothing_claimed()

    def interrupt_and_recover(self, mode):
        process, handle = self.start_parent(mode)
        path, journal = self.await_journal(mode)
        self.assertEqual(journal["launch_contract"], "complete-before-work/v1")
        self.assertFalse(journal.get("launch_complete_at"))
        for row in journal["controllers"]:
            self.assertEqual(row["job_contract"], "windows-owned-job-list/v1")
            self.jobs.add(row["job_name"])
        if mode == "acquisition":
            self.assertIsNone(journal["controllers"][0].get("pid"))
            self.assertEqual(list(self.root.glob("gate-*.json")), [])
        else:
            self.until(lambda: list(self.root.glob("gate-*.json")), "controller never reached commit gate")
        self.assert_no_work()
        self.assertTrue(self.api.TerminateProcess(handle, 1))
        self.assertEqual(self.api.WaitForSingleObject(handle, 5000), 0)
        process.wait(timeout=5)
        self.assertTrue(self.api.CloseHandle(handle))
        self.parent_handles.remove(handle)
        # Windows Popen keeps its own process handle in _handle, which no type stub declares.
        getattr(process, "_handle").Close()
        self.processes.remove(process)
        before = path.read_bytes()
        launcher.check_recovery(self.campaign)
        self.assertEqual(path.read_bytes(), before)
        self.assertFalse((self.directory / "launcher-receipts").exists())
        self.assert_no_work()
        launcher.reconcile_launches(self.campaign)
        self.assertFalse(path.exists())
        receipt = json.loads((self.directory / "launcher-receipts" / path.name).read_bytes())
        self.assertEqual(receipt["source"], json.loads(before))
        self.assertEqual(receipt["terminal"]["proof"]["kind"], "windows-contained-launch")
        for name in self.jobs:
            self.until(lambda: launcher_job.inspect_name(name)["reason"] == "job_absent_after_last_owner",
                       "named job retained after recovery", timeout=5)
        self.assert_no_work()
        preview = launcher.launch(self.campaign, controllers=1, workers=1, provider="codex", dry_run=True)
        self.assertEqual(preview[0]["pid"], None)
        self.assertEqual(list(self.directory.glob("launcher-recovery-*.json")), [])
        self.relaunch()

    def relaunch(self):
        original, started = launcher._spawn, []
        def retain(*args, **kwargs):
            controller = original(*args, **kwargs)
            started.append(controller)
            self.processes.append(controller.process)
            return controller
        with patch.object(launcher, "_spawn", side_effect=retain):
            rows = launcher.launch(self.campaign, controllers=1, workers=1,
                                   provider="codex", stagger=0, max_files=1)
        for path in self.directory.glob("launcher-recovery-*.json"):
            self.jobs.update(row["job_name"] for row in json.loads(path.read_bytes())["controllers"])
        self.assertEqual(started[0].process.wait(timeout=45), 0,
                         Path(rows[0]["log"]).read_text(encoding="utf-8"))
        started[0].process._handle.Close()
        self.processes.remove(started[0].process)
        self.assert_stopped_after_admission(1)
        launcher.reconcile_launches(self.campaign)
        self.assertEqual(list(self.directory.glob("launcher-recovery-*.json")), [])
        for name in self.jobs:
            self.until(lambda: launcher_job.inspect_name(name)["reason"] == "job_absent_after_last_owner",
                       "named job retained after successful relaunch", timeout=5)

    def test_killed_launcher_mid_stagger_recovers_and_relaunches(self):
        self.interrupt_and_recover("stagger")

    def test_killed_launcher_before_pid_publication_recovers_and_relaunches(self):
        self.interrupt_and_recover("acquisition")

    def test_committed_child_before_binding_allows_peer_launch_without_retiring_journal(self):
        original, started = launcher._spawn, []
        def retain(*args, **kwargs):
            controller = original(*args, **kwargs)
            started.append(controller)
            self.processes.append(controller.process)
            return controller
        with patch.object(launcher, "_spawn", side_effect=retain):
            with patch.dict(os.environ, {"REPROSE_INTERRUPTION_HOLD_BINDING": "1"}):
                first_rows = launcher.launch(self.campaign, controllers=1, workers=1,
                                             provider="codex", stagger=0, max_files=1)
            self.until(lambda: list(self.root.glob("held-*.json")), "committed child did not reach binding hold")
            first = next(self.directory.glob("launcher-recovery-*.json"))
            before = first.read_bytes()
            committed = json.loads(before)
            self.assertTrue(committed["launch_complete_at"])
            self.assertEqual(launcher_job.inspect_name(committed["controllers"][0]["job_name"])["state"], "active")
            self.assert_no_work()
            launcher.check_recovery(self.campaign)
            self.assertEqual(first.read_bytes(), before)
            self.assertFalse((self.directory / "launcher-receipts").exists())
            second_rows = launcher.launch(self.campaign, controllers=1, workers=1,
                                          provider="codex", stagger=0, max_files=1)
        self.assertEqual(first.read_bytes(), before)
        self.assertFalse((self.directory / "launcher-receipts" / first.name).exists())
        for path in self.directory.glob("launcher-recovery-*.json"):
            self.jobs.update(row["job_name"] for row in json.loads(path.read_bytes())["controllers"])
        (self.root / "release-binding").touch()
        for controller, row in zip(started, first_rows + second_rows):
            self.assertEqual(controller.process.wait(timeout=45), 0,
                             Path(row["log"]).read_text(encoding="utf-8"))
            controller.process._handle.Close()
            self.processes.remove(controller.process)
        self.assert_stopped_after_admission(2)
        launcher.reconcile_launches(self.campaign)
        self.assertEqual(list(self.directory.glob("launcher-recovery-*.json")), [])
        self.assertEqual(len(list((self.directory / "launcher-receipts").glob("*.json"))), 2)
        for name in self.jobs:
            self.until(lambda: launcher_job.inspect_name(name)["reason"] == "job_absent_after_last_owner",
                       "peer launch named job retained", timeout=5)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "subprocess",
    "subjects": [
        "kaizen_components.process_identity",
        "kaizen_components.reprose_engine.controllers.launcher",
        "kaizen_components.reprose_engine.controllers.launcher_job",
    ],
}


if __name__ == "__main__":
    unittest.main()
