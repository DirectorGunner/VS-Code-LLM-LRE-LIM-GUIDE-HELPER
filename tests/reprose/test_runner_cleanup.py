"""Normal EOF cleanup preserves abort bounds and independent process-tree proof."""

import ctypes
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from typing import Any
import unittest
from unittest.mock import Mock, patch

from kaizen_components import process_identity
from kaizen_components.reprose_engine.coordination import runner_cleanup
from kaizen_components.reprose_engine.coordination.runner_protocol import PROTOCOL, RunnerProtocolClient
from kaizen_components.reprose_engine.coordination.scheduler import ReproseScheduler
from kaizen_components.reprose_engine.monitor.controller_runs import RunExecution
from kaizen_components.reprose_engine.monitor.runner_transport import RunnerClient


ROOT = Path(__file__).resolve().parents[2]
FIXTURE = Path(__file__).with_name("neutral_cleanup_runner.py")
CLIENTS = (RunnerProtocolClient, RunnerClient)


def ready(client, *, supported=True):
    client._consume_line(json.dumps({
        "type": "runner/ready", "protocol": PROTOCOL,
        "capabilities": ["one-task"] + (["live-calls-v1"] if supported else []),
    }).encode("utf-8"))


class CleanupPrimitiveTests(unittest.TestCase):
    def child(self):
        process = Mock(stdin=io.BytesIO(), stdout=io.BytesIO(), stderr=io.BytesIO())
        process.wait.return_value = 0
        return Mock(process=process, _owner=None)

    def test_normal_eof_exits_without_termination_and_still_proves_tree(self):
        child = self.child()
        child.process.wait.side_effect = lambda **kwargs: (
            self.assertTrue(child.process.stdin.closed) or 0
        )
        result = runner_cleanup.close_runner(child, (), timeout=5, graceful=True)
        self.assertTrue(result.proven)
        self.assertIsNone(result.normal_close_error)
        child.terminate_tree.assert_not_called()
        child.prove_absent.assert_called_once_with(0.0)
        self.assertTrue(child.process.stdout.closed and child.process.stderr.closed)

    def test_grace_period_reserves_half_of_existing_budget(self):
        for budget in (5.0, .2, 0.0):
            child = self.child()
            clock = [100.0]
            calls = []

            def wait(*, timeout):
                calls.append(timeout)
                if len(calls) == 1:
                    clock[0] += timeout
                    raise subprocess.TimeoutExpired("neutral", timeout)
                return 1

            child.process.wait.side_effect = wait
            with patch.object(runner_cleanup.time, "monotonic", side_effect=lambda: clock[0]):
                result = runner_cleanup.close_runner(child, (), timeout=budget, graceful=True)
            self.assertAlmostEqual(calls[0], budget / 2)
            self.assertLessEqual(calls[1], budget / 2 + .00001)
            self.assertTrue(result.proven)
            assert result.normal_close_error is not None
            self.assertIn("bounded EOF", result.normal_close_error)
            child.terminate_tree.assert_called_once()

    def test_abort_terminates_before_wait(self):
        child = self.child()
        events = []
        child.terminate_tree.side_effect = lambda: events.append("terminate")
        child.process.wait.side_effect = lambda **kwargs: events.append("wait") or 1
        result = runner_cleanup.close_runner(child, (), timeout=5)
        self.assertEqual(events, ["terminate", "wait"])
        self.assertTrue(result.proven)
        self.assertIsNone(result.normal_close_error)

    def test_root_exit_with_descendant_requires_forced_tree_cleanup(self):
        child = self.child()
        child.prove_absent.side_effect = [RuntimeError("descendant survives"), None]
        result = runner_cleanup.close_runner(child, (), timeout=5, graceful=True)
        self.assertTrue(result.proven)
        child.terminate_tree.assert_called_once()
        self.assertEqual(child.prove_absent.call_count, 2)
        assert result.normal_close_error is not None
        self.assertIn("descendant survives", result.normal_close_error)

    def test_nonzero_exit_is_separate_from_proven_resource_cleanup(self):
        child = self.child()
        child.process.wait.return_value = 2
        result = runner_cleanup.close_runner(child, (), timeout=5, graceful=True)
        self.assertTrue(result.proven)
        assert result.normal_close_error is not None
        self.assertIn("code 2", result.normal_close_error)
        self.assertIn(result.normal_close_error, result.problems)

    def test_interrupted_eof_wait_preserves_interrupt_and_attempts_all_cleanup(self):
        child = self.child()
        interruption = KeyboardInterrupt("stop")
        child.process.wait.side_effect = [interruption, 1]
        result = runner_cleanup.close_runner(child, (), timeout=5, graceful=True)
        self.assertIs(result.interrupt, interruption)
        self.assertTrue(result.proven)
        child.terminate_tree.assert_called_once()
        self.assertTrue(child.process.stdout.closed and child.process.stderr.closed)

    def test_unproven_force_and_reader_exit_never_pass_cleanup(self):
        child = self.child()
        child.process.wait.side_effect = [subprocess.TimeoutExpired("neutral", 1), 1]
        child.prove_absent.side_effect = RuntimeError("tree unproven")
        reader = Mock(name="reader")
        reader.name = "reader"
        reader.is_alive.return_value = True
        result = runner_cleanup.close_runner(child, (reader,), timeout=5, graceful=True)
        self.assertFalse(result.proven)
        self.assertFalse(result.tree_absent)
        self.assertFalse(result.threads_stopped)
        reader.join.assert_called_once()


class ClientCloseTests(unittest.TestCase):
    def test_both_clients_choose_grace_only_for_healthy_retired_work(self):
        cases = ("idle", "legacy", "not-ready", "failed", "bound", "active", "unknown", "closed")
        for kind in CLIENTS:
            for case in cases:
                with self.subTest(client=kind.__name__, case=case):
                    client = kind([sys.executable], cwd=ROOT)
                    if case != "not-ready":
                        ready(client, supported=case != "legacy")
                    if case == "failed":
                        client._failure = "bad protocol"
                    elif case == "bound":
                        # A binding of no kind, which marks the client bound.
                        binding: Any = object()
                        client._bindings["task"] = binding
                    elif case in {"active", "unknown"}:
                        client._call_activity.state = case
                    elif case == "closed":
                        client._closed = True
                    client._owned_child = Mock()
                    report = runner_cleanup.ProcessCleanup(True, True, ())
                    with patch.object(runner_cleanup, "close_runner", return_value=report) as close:
                        client.close()
                    self.assertIs(close.call_args.kwargs["graceful"], case in {"idle", "legacy"})
                    self.assertEqual(close.call_args.kwargs["timeout"], 5.0)

    def test_both_clients_surface_normal_failure_after_preserving_proof(self):
        for kind in CLIENTS:
            client = kind([sys.executable], cwd=ROOT)
            ready(client)
            client._owned_child = Mock()
            report = runner_cleanup.ProcessCleanup(True, True, ("cleanup failed",),
                                                   normal_close_error="cleanup failed")
            with patch.object(runner_cleanup, "close_runner", return_value=report):
                with self.assertRaisesRegex(RuntimeError, "cleanup failed"):
                    client.close()
            self.assertTrue(client.cleanup_proven)
            self.assertEqual(client.failure, "cleanup failed")
            self.assertEqual(client.call_activity()["active_calls"], 0)

    def test_both_clients_reraise_interruption_after_resource_proof(self):
        for kind in CLIENTS:
            client = kind([sys.executable], cwd=ROOT)
            ready(client)
            client._owned_child = Mock()
            interruption = KeyboardInterrupt("stop")
            report = runner_cleanup.ProcessCleanup(True, True, (), interrupt=interruption)
            with patch.object(runner_cleanup, "close_runner", return_value=report):
                with self.assertRaises(KeyboardInterrupt) as caught:
                    client.close()
            self.assertIs(caught.exception, interruption)
            self.assertTrue(client.cleanup_proven)

    def test_normal_failure_reaches_controller_without_falsifying_call_count(self):
        client = RunnerProtocolClient([sys.executable], cwd=ROOT)
        ready(client)
        client._owned_child = Mock()
        # A scheduler built without its constructor, holding what the run's cleanup reads, its run replaced.
        scheduler: Any = object.__new__(ReproseScheduler)
        scheduler._lock = threading.RLock()
        scheduler._clients = {"worker": client}
        scheduler._callers = {}
        scheduler._threads = []
        scheduler._recent = []
        scheduler.run = lambda **kwargs: scheduler._finish_run_cleanup(
            None, [("worker", client)], []
        )
        # A stand-in for the run execution, holding what running the scheduler reads and records.
        controller: Any = SimpleNamespace(
            _scheduler=scheduler, _run_should_stop=None, _run_max_files=None,
            _call_activity=scheduler.call_activity, _update=Mock(), _event=Mock(),
            _finish_row=Mock(return_value=None), _lock=threading.RLock(), _done=threading.Event(),
        )
        report = runner_cleanup.ProcessCleanup(True, True, ("runtime cleanup failed",),
                                               normal_close_error="runtime cleanup failed")
        with patch.object(runner_cleanup, "close_runner", return_value=report):
            RunExecution._run_scheduler(controller)
        published = controller._update.call_args.kwargs
        self.assertEqual(published["status"], "recovery-required")
        self.assertEqual(published["phase"], "scheduler/error")
        self.assertEqual(published["active_calls"], 0)
        self.assertIn("runtime cleanup failed", published["last_result"]["error"])
        self.assertTrue(scheduler.cleanup_proven)
        self.assertIsNone(controller._scheduler)
        controller._finish_row.assert_called_once_with("run-failed", proven=True)
        self.assertTrue(controller._done.is_set())


@unittest.skipUnless(os.name == "nt", "native Windows owned-job cleanup")
class NativeCloseTests(unittest.TestCase):
    def exercise(self, kind, mode):
        parent = Path(os.environ["KAIZEN_TEST_FIXTURE_ROOT"])
        with TemporaryDirectory(prefix="runner-close-", dir=parent) as directory:
            work = Path(directory)
            client = kind([sys.executable, "-B", str(FIXTURE), mode, str(work)], cwd=ROOT)
            descendant_handle = None
            native = ctypes.WinDLL("kernel32", use_last_error=True)
            native.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
            native.OpenProcess.restype = ctypes.c_void_p
            native.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
            native.WaitForSingleObject.restype = ctypes.c_uint32
            try:
                client.start()
                client.wait_ready(5)
                if mode == "survivor":
                    descendant = int((work / "descendant.pid").read_text(encoding="ascii"))
                    # Pin this birth before cleanup; PID lookup alone is not a liveness check.
                    descendant_handle = native.OpenProcess(0x00100000 | 0x1000, 0, descendant)
                    self.assertTrue(descendant_handle, ctypes.get_last_error())
                    descendant_identity = process_identity.identity_from_handle(descendant_handle, descendant)
                    self.assertEqual(descendant_identity["state"], "ok")
                    self.assertEqual(native.WaitForSingleObject(descendant_handle, 0), 0x102)
                if mode == "normal":
                    client.close()
                else:
                    started = time.monotonic()
                    with self.assertRaises(RuntimeError):
                        client.close(timeout=.2 if mode == "blocked" else 5)
                    if mode == "blocked":
                        self.assertLess(time.monotonic() - started, 1)
                self.assertTrue(client.cleanup_proven, client.cleanup_findings)
                self.assertTrue(client._owned_child.tree_absent)
                self.assertTrue(client._owned_child.root_reaped)
                self.assertTrue(client._owned_child._owner.state == "released")
                self.assertFalse(client._reader.is_alive() or client._stderr_reader.is_alive())
                if mode == "normal":
                    self.assertTrue((work / "eof-cleanup.complete").is_file())
                    self.assertEqual(client.process.returncode, 0)
                if mode == "survivor":
                    self.assertEqual(native.WaitForSingleObject(descendant_handle, 1000), 0)
            finally:
                try:
                    client.close()
                    self.assertTrue(client.cleanup_proven)
                finally:
                    if descendant_handle is not None:
                        self.assertEqual(process_identity.close_handle(descendant_handle), {"state": "ok"})
        self.assertFalse(work.exists())

    def test_both_transports_allow_eof_cleanup_before_exit(self):
        for kind in CLIENTS:
            with self.subTest(client=kind.__name__):
                self.exercise(kind, "normal")

    def test_both_transports_report_runtime_cleanup_failure(self):
        for kind in CLIENTS:
            with self.subTest(client=kind.__name__):
                self.exercise(kind, "error")

    def test_both_transports_force_and_prove_surviving_descendant(self):
        for kind in CLIENTS:
            with self.subTest(client=kind.__name__):
                self.exercise(kind, "survivor")

    def test_both_transports_force_unresponsive_eof_within_close_budget(self):
        for kind in CLIENTS:
            with self.subTest(client=kind.__name__):
                self.exercise(kind, "blocked")


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "subprocess",
    "subjects": [
        "kaizen_components.process_identity",
        "kaizen_components.reprose_engine.coordination.runner_cleanup",
        "kaizen_components.reprose_engine.coordination.runner_protocol",
        "kaizen_components.reprose_engine.coordination.scheduler",
        "kaizen_components.reprose_engine.monitor.controller_runs",
        "kaizen_components.reprose_engine.monitor.runner_transport",
    ],
}


if __name__ == "__main__":
    unittest.main()
