"""Provider lifecycle evidence counts exchanges independently of assigned tasks."""

import io
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from kaizen_components.reprose_engine.coordination.runner_protocol import (
    PROTOCOL, RunnerProtocolClient, TaskBinding,
)
from kaizen_components.reprose_engine.coordination.scheduler import ReproseScheduler
from kaizen_components.reprose_engine.monitor.runner_transport import RunnerClient
from kaizen_components.reprose_engine.runners import provider_process as provider
from kaizen_components.reprose_engine.runners import provider_process_jobs as provider_jobs
from kaizen_components.reprose_engine.runners import codex_runner


ROOT = Path(__file__).resolve().parents[2]
CLIENTS = (RunnerProtocolClient, RunnerClient)


def receive(client, kind, **fields):
    event = {"type": kind, "protocol": PROTOCOL, **fields}
    if kind != "runner/ready":
        event.setdefault("task_id", "task")
        event.setdefault("execution_id", "execution")
    client._consume_line(json.dumps(event).encode("utf-8"))


def prepared(kind, *, capable=True, callback=None):
    client = kind([sys.executable], cwd=ROOT, on_event=callback)
    capabilities = ["one-task"] + (["live-calls-v1"] if capable else [])
    receive(client, "runner/ready", capabilities=capabilities)
    with patch.object(client, "_send" if kind is RunnerProtocolClient else "send"):
        if kind is RunnerProtocolClient:
            binding = TaskBinding("task", "execution", "page.md", "a" * 64,
                                  "b" * 64, "generation")
            client.submit_task(binding, {"spans": [{"id": "span"}]})
        else:
            client.submit_task(execution_id="execution", task_id="task",
                               packet={"spans": [{"id": "span"}]})
    receive(client, "task/started")
    return client


def lifecycle(client, state, call_id="call", **fields):
    receive(client, "task/progress", spans_processed=0,
            live_call={"id": call_id, "state": state}, **fields)


class ProtocolActivityTests(unittest.TestCase):
    def test_both_protocols_count_provider_calls_between_task_boundaries(self):
        for kind in CLIENTS:
            with self.subTest(kind=kind.__name__):
                client = prepared(kind)
                self.assertEqual(client.call_activity(), {"active_calls": 0, "active_workers": 1})
                lifecycle(client, "active")
                self.assertEqual(client.call_activity()["active_calls"], 1)
                receive(client, "task/progress", spans_processed=1)
                self.assertEqual(client.call_activity()["active_calls"], 1)
                receive(client, "task/progress", spans_processed=1,
                        live_call={"id": "call", "state": "idle"})
                self.assertEqual(client.call_activity(), {"active_calls": 0, "active_workers": 1})
                receive(client, "task/progress", spans_processed=1,
                        live_call={"id": "repair", "state": "active"})
                receive(client, "task/progress", spans_processed=1,
                        live_call={"id": "repair", "state": "idle"})
                receive(client, "task/completed", patches=[])
                client.wait_task("task", 1)
                self.assertEqual(client.call_activity(), {"active_calls": 0, "active_workers": 0})

    def test_unknown_survives_terminal_retirement_until_tree_absence(self):
        for kind in CLIENTS:
            with self.subTest(kind=kind.__name__):
                client = prepared(kind)
                lifecycle(client, "active")
                lifecycle(client, "unknown")
                receive(client, "task/failed", retryable=False, error="cleanup unproven")
                client.wait_task("task", 1)
                self.assertEqual(client.call_activity(), {"active_calls": None, "active_workers": 0})
                client.close()
                self.assertEqual(client.call_activity()["active_calls"], 0)

    def test_failed_owned_close_keeps_unknown_until_later_absence_proof(self):
        for kind in CLIENTS:
            with self.subTest(kind=kind.__name__):
                client = prepared(kind)
                lifecycle(client, "active")
                lifecycle(client, "unknown")
                receive(client, "task/failed", retryable=False, error="cleanup unproven")
                client.wait_task("task", 1)
                client._owned_child = Mock()
                report = SimpleNamespace(tree_absent=False, threads_stopped=True,
                                         streams_closed=True, problems=("descendant survives",),
                                         interrupt=None, normal_close_error=None)
                module = sys.modules[kind.__module__]
                with patch.object(module.runner_cleanup, "close_runner", return_value=report):
                    with self.assertRaises(RuntimeError):
                        client.close()
                    self.assertIsNone(client.call_activity()["active_calls"])
                    report.tree_absent = True
                    report.problems = ()
                    client.close()
                self.assertEqual(client.call_activity()["active_calls"], 0)

    def test_terminal_without_call_end_invalidates_precision(self):
        for kind in CLIENTS:
            client = prepared(kind)
            lifecycle(client, "active")
            receive(client, "task/completed", patches=[])
            self.assertIsNotNone(client.failure)
            self.assertIsNone(client.call_activity()["active_calls"])

    def test_unadvertised_runner_is_unknown_and_cannot_emit_lifecycle(self):
        for kind in CLIENTS:
            client = prepared(kind, capable=False)
            self.assertIsNone(client.call_activity()["active_calls"])
            lifecycle(client, "active")
            self.assertIsNotNone(client.failure)
            self.assertIsNone(client.call_activity()["active_calls"])

    def test_invalid_lifecycle_is_rejected_before_callback(self):
        invalid = (
            {"id": "", "state": "active"}, {"id": True, "state": "active"},
            {"id": "call", "state": []},
            {"id": "call", "state": "bogus"}, {"id": "call", "state": "active", "extra": 0},
        )
        for kind in CLIENTS:
            for value in invalid:
                with self.subTest(kind=kind.__name__, value=value):
                    callback = Mock()
                    client = prepared(kind, callback=callback)
                    callback.reset_mock()
                    receive(client, "task/progress", spans_processed=0, live_call=value)
                    callback.assert_not_called()
                    self.assertIsNotNone(client.failure)
                    self.assertIsNone(client.call_activity()["active_calls"])

    def test_duplicate_and_mismatched_lifecycle_cannot_change_counts(self):
        transitions = (
            ("active", "call", {}), ("idle", "different", {}),
            ("idle", "call", {"task_id": "wrong"}),
            ("idle", "call", {"execution_id": "wrong"}),
        )
        for kind in CLIENTS:
            for state, call_id, fields in transitions:
                with self.subTest(kind=kind.__name__, state=state, fields=fields):
                    callback = Mock()
                    client = prepared(kind, callback=callback)
                    lifecycle(client, "active")
                    callback.reset_mock()
                    lifecycle(client, state, call_id, **fields)
                    callback.assert_not_called()
                    self.assertIsNotNone(client.failure)
                    self.assertIsNone(client.call_activity()["active_calls"])

    def test_callback_failure_invalidates_count_and_stops_protocol(self):
        for kind in CLIENTS:
            callback = Mock()
            client = prepared(kind, callback=callback)
            callback.side_effect = RuntimeError("publication failed")
            lifecycle(client, "active")
            self.assertIsNotNone(client.failure)
            self.assertIsNone(client.call_activity()["active_calls"])

    def test_finished_call_ids_cannot_be_reused_or_end_a_new_attempt(self):
        for kind in CLIENTS:
            for state in ("active", "idle"):
                with self.subTest(kind=kind.__name__, state=state):
                    client = prepared(kind)
                    lifecycle(client, "active", "first")
                    lifecycle(client, "idle", "first")
                    if state == "idle":
                        lifecycle(client, "active", "second")
                    lifecycle(client, state, "first")
                    self.assertIsNotNone(client.failure)
                    self.assertIsNone(client.call_activity()["active_calls"])

    def test_six_workers_reduce_calls_without_reducing_allocated_capacity(self):
        clients = [prepared(RunnerProtocolClient) for _ in range(6)]
        scheduler = object.__new__(ReproseScheduler)
        scheduler._lock = threading.RLock()
        scheduler._clients = {str(index): client for index, client in enumerate(clients)}
        for client in clients:
            lifecycle(client, "active")
        self.assertEqual(scheduler.call_activity(), {"active_calls": 6, "active_workers": 6})
        for client in clients[:4]:
            lifecycle(client, "idle")
        self.assertEqual(scheduler.call_activity(), {"active_calls": 2, "active_workers": 6})
        for client in clients[4:]:
            lifecycle(client, "idle")
        self.assertEqual(scheduler.call_activity(), {"active_calls": 0, "active_workers": 6})
        self.assertEqual(len(scheduler._clients), 6)
        lifecycle(clients[0], "unknown", "uncertain-spawn")
        self.assertEqual(scheduler.call_activity(), {"active_calls": None, "active_workers": 6})


class ProviderActivityTests(unittest.TestCase):
    def invoke(self, child, events):
        with patch.object(provider, "spawn_provider", return_value=child):
            return provider.run_provider(["synthetic"], cwd=str(ROOT), env={},
                                         stdin=io.BytesIO(b"prompt"), timeout=1,
                                         on_lifecycle=events)

    def test_success_counts_only_spawned_owned_call(self):
        events = []
        child = Mock(returncode=0)
        child.communicate.side_effect = lambda timeout: (
            self.assertEqual(events, ["active"]) or b"output", b"error")
        with patch.object(provider, "shutdown_completed_child", return_value=[]):
            self.assertEqual(self.invoke(child, events.append), (0, b"output", b"error"))
        self.assertEqual(events, ["active", "idle"])

    def test_timeout_proof_controls_final_observation(self):
        for proven in (True, False):
            events = []
            child = Mock(returncode=9)
            child.communicate.side_effect = subprocess.TimeoutExpired("synthetic", 1)
            with patch.object(provider, "cleanup_failed_child", return_value=(
                b"output", b"error", [], proven, None,
            )), self.assertRaises(provider_jobs.ProviderInvocationError):
                self.invoke(child, events.append)
            self.assertEqual(events, ["active", "idle" if proven else "unknown"])

    def test_interruption_preserves_cleanup_and_observation(self):
        interruption = KeyboardInterrupt("stop")
        child = Mock(returncode=9)
        child.communicate.side_effect = interruption
        events = []
        with patch.object(provider, "cleanup_failed_child", return_value=(
            b"output", b"error", [], True, None,
        )), self.assertRaises(KeyboardInterrupt) as caught:
            self.invoke(child, events.append)
        self.assertIs(caught.exception, interruption)
        self.assertEqual(events, ["active", "idle"])

    def test_callback_failure_after_spawn_still_cleans_owned_child(self):
        child = Mock(returncode=9)
        callback = Mock(side_effect=RuntimeError("cannot publish"))
        with patch.object(provider, "cleanup_failed_child", return_value=(
            b"output", b"error", [], True, None,
        )) as cleanup, self.assertRaises(Exception):
            self.invoke(child, callback)
        cleanup.assert_called_once()

    def test_unproven_success_cleanup_never_reports_idle(self):
        child = Mock(returncode=0)
        child.communicate.return_value = (b"output", b"error")
        events = []
        with patch.object(provider, "shutdown_completed_child", return_value=["tree remains"]), \
                self.assertRaises(provider_jobs.ProviderInvocationError):
            self.invoke(child, events.append)
        self.assertEqual(events, ["active", "unknown"])

    def test_spawn_failure_does_not_invent_an_active_or_finished_call(self):
        events = []
        with patch.object(provider, "spawn_provider", side_effect=RuntimeError("spawn failed")), \
                self.assertRaises(provider_jobs.ProviderInvocationError):
            provider.run_provider(["synthetic"], cwd=str(ROOT), env={},
                                  stdin=io.BytesIO(b"prompt"), timeout=1,
                                  on_lifecycle=events.append)
        self.assertEqual(events, ["unknown"])

    def test_other_cleanup_failure_does_not_erase_proven_tree_absence(self):
        child = Mock(returncode=0, tree_absent=True, root_reaped=True)
        child.communicate.return_value = (b"output", b"error")
        events = []
        with patch.object(provider, "shutdown_completed_child", return_value=["stream close failed"]), \
                self.assertRaises(provider_jobs.ProviderInvocationError):
            self.invoke(child, events.append)
        self.assertEqual(events, ["active", "idle"])


class RunnerEmissionTests(unittest.TestCase):
    def test_both_provider_adapters_bind_lifecycle_to_current_task(self):
        claude_module = sys.modules[codex_runner.ClaudeRunner.__module__]
        parent = Path(os.environ["KAIZEN_TEST_FIXTURE_ROOT"])
        parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(prefix="call-emission-", dir=parent) as directory:
            scratch = Path(directory)
            for kind in (codex_runner.ClaudeRunner, codex_runner.CodexRunner):
                with self.subTest(kind=kind.__name__):
                    runner = object.__new__(kind)
                    runner.args = SimpleNamespace(runner_model=None, runner_effort=None, call_timeout=1)
                    runner.scratch = scratch
                    runner.executable = "never-executed"
                    runner.context_flags = []
                    runner.write_lock = threading.Lock()
                    emitted = []
                    def invoke(*args, **kwargs):
                        callback = kwargs["on_lifecycle"]
                        callback("active")
                        callback("idle")
                        return 0, b'{"type":"result","structured_output":{"patches":[]}}', b""
                    module = codex_runner if kind is codex_runner.CodexRunner else claude_module
                    with patch.object(claude_module, "_emit", side_effect=lambda event, lock: emitted.append(event)), \
                            patch.object(module, "run_provider", side_effect=invoke):
                        report = runner._reporter("execution", "task")
                        report(1)
                        if kind is codex_runner.CodexRunner:
                            call = SimpleNamespace(schema_path=scratch / "schema.json",
                                                   answer_path=scratch / "answer.json",
                                                   prompt_reader=lambda: io.BytesIO(b"prompt"))
                            with patch.object(runner, "_command_prefix", return_value=["never-executed"]), \
                                    patch.object(runner, "_answer_evidence", return_value=(
                                        b'{"patches":[]}', "readable", None, 14, "observed",
                                    )):
                                runner._call_held(call, {}, "task", "author", Mock())
                        else:
                            runner._call_provider("prompt", "task", "author", Mock())
                        callback = runner._provider_lifecycle("task")
                        callback("active")
                        callback("idle")
                    events = [event for event in emitted if "live_call" in event]
                    self.assertEqual([event["live_call"]["state"] for event in events],
                                     ["active", "idle", "active", "idle"])
                    self.assertEqual(events[0]["live_call"]["id"], events[1]["live_call"]["id"])
                    self.assertEqual(events[2]["live_call"]["id"], events[3]["live_call"]["id"])
                    self.assertNotEqual(events[0]["live_call"]["id"], events[2]["live_call"]["id"])
                    self.assertTrue(events[0]["live_call"]["id"])
                    for event in events:
                        self.assertEqual((event["task_id"], event["execution_id"], event["spans_processed"]),
                                         ("task", "execution", 1))
        self.assertFalse(scratch.exists())


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "subprocess",
    "subjects": [
        "kaizen_components.reprose_engine.coordination.runner_protocol",
        "kaizen_components.reprose_engine.coordination.scheduler",
        "kaizen_components.reprose_engine.monitor.runner_transport",
        "kaizen_components.reprose_engine.runners.codex_runner",
        "kaizen_components.reprose_engine.runners.provider_process",
        "kaizen_components.reprose_engine.runners.provider_process_jobs",
    ],
}


if __name__ == "__main__":
    unittest.main()
