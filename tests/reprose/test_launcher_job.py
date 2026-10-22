"""Native detached job lifetime, atomic creation, and read-only inspection tests."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import uuid4

from kaizen_components.reprose_engine.controllers import launcher_job as jobs


ROOT = Path(__file__).resolve().parents[2]
LAUNCH = "20260924T080000-" + "a" * 32


class JobPopen(subprocess.Popen):
    def __new__(cls, owner, job, *args, **kwargs):
        process = super().__new__(cls)
        owner.process = process
        return process

    def __init__(self, owner, job, *args, **kwargs):
        self.job = job
        super().__init__(*args, **kwargs)

    def _execute_child(self, *args, **kwargs):
        jobs.execute_child(self.job, self, *args, **kwargs)


FIXTURE = '''from pathlib import Path
import json
import os
import subprocess
import sys
import time
from types import SimpleNamespace
from kaizen_components.orchestration.children import _resume_main_thread
from kaizen_components.reprose_engine.controllers import launcher_job as jobs
from tests.reprose.test_launcher_job import JobPopen

mode, location = sys.argv[1:3]
root = Path(location)
def publish(name, text):
    temporary = root / (name + '.pending')
    temporary.write_text(text, encoding='utf-8')
    temporary.replace(root / name)

if mode == 'creator':
    job = jobs.NamedJob.create(sys.argv[3])
    owner = SimpleNamespace(process=None)
    process = JobPopen(owner, job, [sys.executable, '-B', __file__, 'waiter', location],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        close_fds=True, creationflags=0x00000004 | 0x08000000)
    _resume_main_thread(process)
    publish('creator-ready.json', json.dumps({'pid': process.pid}))
    os._exit(17)
if mode == 'root':
    child = subprocess.Popen([sys.executable, '-B', __file__, 'waiter', location],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    publish('child.json', json.dumps({'pid': child.pid}))
    os._exit(0)
publish('waiter-ready', str(os.getpid()))
deadline = time.monotonic() + 30
while not (root / 'release').exists() and time.monotonic() < deadline:
    time.sleep(0.01)
publish('waiter-exit', 'done')
'''


class JobNameTests(unittest.TestCase):
    def test_names_bind_every_launch_component_and_global_namespace(self):
        name = jobs.make_name(LAUNCH, 1, "b" * 32)
        self.assertTrue(name.startswith("Global\\kaizen-reprose-"))
        self.assertTrue(jobs.valid_name(name))
        self.assertNotEqual(name, jobs.make_name(LAUNCH, 2, "b" * 32))
        self.assertNotEqual(name, jobs.make_name(LAUNCH, 1, "c" * 32))

    def test_malformed_identity_cannot_target_arbitrary_jobs(self):
        for launch, index, token in (("arbitrary", 1, "b" * 32), (LAUNCH, True, "b" * 32),
                                    (LAUNCH, 0, "b" * 32), (LAUNCH, 65, "b" * 32),
                                    (LAUNCH, 1, "x" * 32)):
            with self.subTest(index=index, launch=launch, token=token):
                with self.assertRaises(ValueError):
                    jobs.make_name(launch, index, token)
        result = jobs.inspect_name("Global\\arbitrary-job")
        self.assertEqual(result["state"], "unavailable")
        self.assertEqual(result["reason"], "invalid_job_name")

    def test_unsupported_platform_does_not_claim_absence(self):
        with patch.object(jobs, "_IS_WINDOWS", False):
            self.assertEqual(jobs.inspect_name(jobs.make_name(LAUNCH, 1, "b" * 32))["state"],
                             "unavailable")


@unittest.skipUnless(os.name == "nt", "Windows named job ownership")
class NativeJobTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.script = self.root / "job_fixture.py"
        self.script.write_text(FIXTURE, encoding="utf-8")
        self.name = jobs.make_name(LAUNCH, 1, uuid4().hex)
        self.job = jobs.NamedJob.create(self.name)
        self.addCleanup(self.job.close)
        self.addCleanup(self.settle)

    def settle(self):
        (self.root / "release").touch()
        result = jobs.terminate_and_wait(self.name)
        self.assertEqual(result["state"], "empty", result)

    def wait_path(self, name):
        path = self.root / name
        deadline = time.monotonic() + 10
        while not path.exists() and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertTrue(path.exists(), name)
        return path

    def wait_absent(self):
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            result = jobs.inspect_name(self.name)
            if result["reason"] == "job_absent_after_last_owner":
                return
            time.sleep(0.01)
        self.fail(f"job still accessible: {result}")

    def start(self, mode="waiter"):
        from kaizen_components.orchestration.children import _resume_main_thread

        owner = SimpleNamespace(process=None)
        process = JobPopen(owner, self.job, [sys.executable, "-B", str(self.script), mode, str(self.root)],
                           cwd=str(ROOT), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, close_fds=True,
                           creationflags=0x00000004 | 0x08000000)
        self.addCleanup(self.reap, process)
        _resume_main_thread(process)
        return process

    def reap(self, process):
        (self.root / "release").touch()
        self.assertEqual(jobs.terminate_and_wait(self.name)["state"], "empty")
        process.wait(timeout=10)
        process._handle.Close()

    def test_missing_job_is_empty_and_created_job_is_empty(self):
        missing = jobs.make_name(LAUNCH, 2, uuid4().hex)
        self.assertEqual(jobs.inspect_name(missing)["reason"], "job_absent_after_last_owner")
        self.assertEqual(jobs.inspect_name(self.name)["reason"], "job_empty")
        self.job.close()
        self.assertEqual(jobs.inspect_name(self.name)["reason"], "job_absent_after_last_owner")
        self.job.close()

    def test_name_collision_fails_without_closing_original_job(self):
        with self.assertRaisesRegex(OSError, "already exists"):
            jobs.NamedJob.create(self.name)
        self.assertEqual(jobs.inspect_name(self.name)["reason"], "job_empty")

    def test_access_denial_does_not_claim_job_absence(self):
        with patch.object(jobs._kernel32, "OpenJobObjectW", return_value=0):
            with patch.object(jobs.ctypes, "get_last_error", return_value=5):
                result = jobs.inspect_name(self.name)
        self.assertEqual(result["state"], "unavailable")
        self.assertEqual(result["winerror"], 5)

    def test_live_owner_observation_and_retained_dead_process_handle(self):
        from kaizen_components import process_identity

        process = self.start()
        self.wait_path("waiter-ready")
        identity = process_identity.capture_identity(process.pid, query_only=True)
        self.assertEqual(identity["state"], "ok")
        self.assertEqual(jobs.observe_owner(identity), identity)
        self.assertEqual(jobs.terminate_and_wait(self.name)["state"], "empty")
        process.wait(timeout=10)
        observed = jobs.observe_owner(identity)
        self.assertEqual(observed["reason"], "exited", observed)
        self.assertEqual(observed.get("observation"), "process_handle_signaled")

    def test_owner_access_failure_stays_unavailable(self):
        from kaizen_components import process_identity

        identity = process_identity.capture_identity(os.getpid(), query_only=True)
        with patch.object(jobs._kernel32, "OpenProcess", return_value=0):
            with patch.object(jobs.ctypes, "get_last_error", return_value=5):
                result = jobs.observe_owner(identity)
        self.assertEqual(result["reason"], "owner_open_failed")
        self.assertEqual(result["win32_error"], 5)

    def test_query_failure_does_not_claim_empty_and_releases_query_handle(self):
        with patch.object(jobs._kernel32, "QueryInformationJobObject", return_value=0):
            with patch.object(jobs.ctypes, "get_last_error", return_value=5):
                self.assertEqual(jobs.inspect_name(self.name)["state"], "unavailable")
        self.job.close()
        self.assertEqual(jobs.inspect_name(self.name)["reason"], "job_absent_after_last_owner")

    def test_atomic_creation_contains_process_without_assignment_call(self):
        with patch.object(jobs._kernel32, "AssignProcessToJobObject", side_effect=AssertionError("gap")):
            process = self.start()
        self.wait_path("waiter-ready")
        self.assertIsNone(process.poll())
        self.assertEqual(jobs.inspect_name(self.name)["state"], "active")

    def test_last_owner_exit_terminates_orphan_descendant_after_root_exits(self):
        process = self.start("root")
        self.wait_path("child.json")
        child_pid = int(self.wait_path("waiter-ready").read_text())
        child_handle = subprocess._winapi.OpenProcess(0x00100000, False, child_pid)
        self.addCleanup(subprocess._winapi.CloseHandle, child_handle)
        self.assertEqual(process.wait(timeout=10), 0)
        result = jobs.inspect_name(self.name)
        self.assertEqual(result["state"], "active", result)
        self.assertGreater(result["active_processes"], 0)
        self.job.close()
        self.assertEqual(subprocess._winapi.WaitForSingleObject(child_handle, 10000), 0)
        self.assertFalse((self.root / "waiter-exit").exists())
        self.assertEqual(jobs.inspect_name(self.name)["reason"], "job_absent_after_last_owner")

    def test_creator_abrupt_exit_preserves_live_job_without_handle_holder(self):
        self.job.close()
        process = subprocess.Popen([sys.executable, "-B", str(self.script), "creator",
                                    str(self.root), self.name], cwd=str(ROOT),
                                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL, creationflags=0x08000000)
        self.addCleanup(self.reap, process)
        self.assertEqual(process.wait(timeout=10), 17)
        self.wait_path("creator-ready.json")
        child_pid = int(self.wait_path("waiter-ready").read_text())
        child_handle = subprocess._winapi.OpenProcess(0x00100000, False, child_pid)
        self.addCleanup(subprocess._winapi.CloseHandle, child_handle)
        self.assertEqual(jobs.inspect_name(self.name)["state"], "active")
        self.assertEqual(jobs.terminate_and_wait(self.name)["state"], "empty")
        self.assertEqual(subprocess._winapi.WaitForSingleObject(child_handle, 10000), 0)
        self.wait_absent()

    def test_interrupt_after_native_creation_keeps_exact_process_ownership(self):
        native_create = jobs._kernel32.CreateProcessW
        owner = SimpleNamespace(process=None)

        def interrupt(*args):
            self.assertTrue(native_create(*args))
            raise KeyboardInterrupt("after contained acquisition")

        try:
            with patch.object(jobs._kernel32, "CreateProcessW", side_effect=interrupt):
                with self.assertRaises(KeyboardInterrupt):
                    JobPopen(owner, self.job, [sys.executable, "-B", str(self.script), "waiter", str(self.root)],
                             cwd=str(ROOT), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, close_fds=True, creationflags=0x00000004 | 0x08000000)
            self.assertTrue(owner.process._child_created)
            self.assertGreater(owner.process.pid, 0)
            self.assertEqual(jobs.inspect_name(self.name)["state"], "active")
            self.assertFalse((self.root / "waiter-ready").exists())
        finally:
            if owner.process and getattr(owner.process, "_child_created", False):
                self.reap(owner.process)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "subprocess",
    "subjects": [
        "kaizen_components.orchestration.children",
        "kaizen_components.process_identity",
        "kaizen_components.reprose_engine.controllers.launcher_job",
    ],
}


if __name__ == "__main__":
    unittest.main()
