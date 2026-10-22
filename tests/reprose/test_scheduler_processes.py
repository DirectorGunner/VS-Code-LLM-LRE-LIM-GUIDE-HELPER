"""Run the database scheduler with two real neutral runner processes: a stop request on the controller's row drains
the files in flight, a failing result sink drains the run and surfaces after the workers settle, and every runner
client's cleanup is proven."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import threading
import time
import unittest

from tests.reprose import campaign_fixture
from tests.reprose.test_fidelity_review import Reviewer
from kaizen_components.reprose_engine.coordination.runner_protocol import RunnerProtocolClient
from kaizen_components.reprose_engine.coordination.scheduler import ReproseScheduler
from kaizen_components.reprose_engine.coordination.scheduler_settings import SchedulerError, SchedulerSettings
from kaizen_components.reprose_engine.database import connection, controllers, tasks

RUNNER = Path(__file__).with_name("neutral_held_runner.py")
WORK = Path(os.environ["KAIZEN_TEST_FIXTURE_ROOT"]) / "reprose_process_fixtures"
SOURCE = b"# Fixture\n\nThe worker reads each item from the queue.\n"


def wait_for(predicate, *, timeout: float = 12) -> None:
    deadline = time.monotonic() + timeout
    while not predicate():
        if time.monotonic() >= deadline:
            raise AssertionError("fixture synchronization deadline exceeded")
        time.sleep(.01)


@unittest.skipUnless(os.name == "nt", "current owned runner containment supports Windows only")
class SchedulerProcessTests(unittest.TestCase):
    def setUp(self) -> None:
        WORK.mkdir(parents=True, exist_ok=True)
        self.fixture = Path(tempfile.mkdtemp(prefix="scheduler-", dir=WORK)).resolve()
        self.fixture.relative_to(WORK.resolve())
        # Anchored before the process cleanup is registered, so the anchors still point here while it runs.
        campaign_fixture.anchor_campaigns(self, self.fixture)
        self.database = connection.database_path()
        self.database.relative_to(self.fixture)
        self.control = self.fixture / "control"
        self.clients: list[RunnerProtocolClient] = []
        self.scheduler: ReproseScheduler | None = None
        self.scheduler_thread: threading.Thread | None = None
        self.addCleanup(self.cleanup_processes)
        self.control.mkdir()
        source = self.fixture / "source"
        source.mkdir()
        for name in ("alpha", "beta", "gamma", "omega"):
            (source / f"{name}.md").write_bytes(SOURCE)
        pair, _ = campaign_fixture.initialize(self, self.fixture, source)
        self.root = pair.work_folder
        self.campaign_id = pair.campaign_id
        self.controller_id = controllers.controller_id_for("codex", os.getpid())
        controllers.join(self.controller_id, self.campaign_id, harness="codex", pid=os.getpid(), workers=2,
                         max_total_workers=2, stale_seconds=600, path=self.database)

    def cleanup_processes(self) -> None:
        failures = []
        if self.scheduler is not None:
            try:
                self.scheduler.drain()
                (self.control / "release-all").touch()
                if self.scheduler_thread is not None:
                    self.scheduler_thread.join(25)
                    self.assertFalse(self.scheduler_thread.is_alive(), "scheduler thread remained live")
                self.assertTrue(self.scheduler.cleanup_proven)
            except Exception as exc:
                failures.append(f"scheduler cleanup: {exc}")
        for client in self.clients:
            try:
                client.close()
                self.assertTrue(client.cleanup_proven, client.cleanup_findings)
                process = client.process
                assert process is not None
                self.assertIsNotNone(process.poll())
                for thread in (client._reader, client._stderr_reader):
                    self.assertTrue(thread is None or not thread.is_alive())
            except Exception as exc:
                failures.append(f"client {client.pid} cleanup: {exc}")
        self.assertEqual(failures, [], "fixture retained until every resource cleanup is proven")
        target = self.fixture.resolve(strict=True)
        relative = target.relative_to(WORK.resolve(strict=True))
        self.assertTrue(relative.parts and len(relative.parts) == 1)
        self.assertFalse(self.fixture.is_symlink())
        shutil.rmtree(target)
        self.assertFalse(target.exists())

    def run_scheduler(self, *, on_result=None, should_stop=None) -> tuple[list, list]:
        results, errors = [], []

        def client_factory(*args, **kwargs):
            client = RunnerProtocolClient(*args, **kwargs)
            self.clients.append(client)
            return client

        scheduler = self.scheduler = ReproseScheduler(
            self.root, [sys.executable, "-B", str(RUNNER), "--control-root", str(self.control)],
            controller_id=self.controller_id, settings=SchedulerSettings(workers=2, task_timeout=25),
            client_factory=client_factory, on_result=on_result, database=self.database, caller_factory=Reviewer,
        )

        def run():
            try:
                results.append(scheduler.run(should_stop=should_stop))
            except BaseException as exc:
                errors.append(exc)

        self.scheduler_thread = threading.Thread(target=run, name="scheduler-process-test", daemon=False)
        self.scheduler_thread.start()
        wait_for(lambda: len(list(self.control.glob("started-*.json"))) == 2 or bool(errors))
        self.assertEqual(errors, [])
        self.assertEqual(len(scheduler.active_claims()), 2)
        return results, errors

    def assert_scheduler_settled(self) -> None:
        assert self.scheduler is not None and self.scheduler_thread is not None
        self.scheduler_thread.join(25)
        self.assertFalse(self.scheduler_thread.is_alive())
        self.assertTrue(self.scheduler.cleanup_proven)
        self.assertEqual(self.scheduler.active_claims(), [])
        self.assertEqual(len(list(self.control.glob("started-*.json"))), 2)
        requests = [json.loads(line) for path in self.control.glob("requests-*.jsonl")
                    for line in path.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([row["type"] for row in requests], ["task/start", "task/start"])
        by_state = tasks.counts(self.campaign_id, path=self.database)["by_state"]
        self.assertEqual((by_state["done"], by_state["ready"], by_state["claimed"]), (2, 2, 0))

    def stop_requested(self) -> bool:
        row = controllers.get(self.controller_id, path=self.database)
        return bool(row and row["stop_requested"])

    def test_a_stop_request_on_the_row_drains_the_files_in_flight(self) -> None:
        results, errors = self.run_scheduler(should_stop=self.stop_requested)
        asked = controllers.request_stop(campaign_id=self.campaign_id, reason="shutdown", path=self.database)
        self.assertEqual(asked, [self.controller_id])
        (self.control / "release-all").touch()
        self.assert_scheduler_settled()
        self.assertEqual(errors, [])
        self.assertEqual(results[0]["stop_reason"], "stopped")
        self.assertEqual((results[0]["claimed"], results[0]["completed"]), (2, 2))
        self.assertEqual({row["outcome"] for row in results[0]["results"]}, {"completed"})

    def test_a_native_rate_denial_blocks_reclaims_without_a_guard_or_runner_restart(self) -> None:
        (self.control / "rate-limit-alpha").touch()
        results, errors = self.run_scheduler()
        scheduler = self.scheduler
        assert scheduler is not None and self.scheduler_thread is not None
        (self.control / "release-alpha").touch()
        wait_for(lambda: scheduler.stop_reason == "blocked")
        (self.control / "release-all").touch()
        self.scheduler_thread.join(25)
        self.assertFalse(self.scheduler_thread.is_alive())
        self.assertEqual(errors, [])
        self.assertTrue(scheduler.cleanup_proven)
        self.assertEqual(scheduler.active_claims(), [])
        result = results[0]
        self.assertEqual((result["stop_reason"], result["claimed"], result["restarts"]), ("blocked", 2, 0))
        self.assertEqual(result["backoffs"], 0)
        failures = [r for r in result["results"] if r["outcome"] == "runner-failed"]
        self.assertEqual(len(failures), 1)
        self.assertFalse(failures[0]["retryable"])
        states = tasks.counts(self.campaign_id, path=self.database)["by_state"]
        self.assertEqual((states["done"], states["ready"], states["claimed"]), (1, 3, 0))
        requests = [json.loads(line) for path in self.control.glob("requests-*.jsonl")
                    for line in path.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([r["type"] for r in requests], ["task/start", "task/start"])

    def test_a_failing_result_sink_drains_the_run_and_surfaces_after_the_workers_settle(self) -> None:
        calls = []
        original_error = "result recording failed: " + "x" * 1200

        def result_sink(event):
            calls.append(dict(event))
            if len(calls) == 1:
                raise OSError(original_error)

        results, errors = self.run_scheduler(on_result=result_sink)
        (self.control / "release-alpha").touch()
        scheduler = self.scheduler
        assert scheduler is not None
        wait_for(lambda: scheduler._drain.is_set())
        (self.control / "release-beta").touch()
        self.assert_scheduler_settled()
        self.assertEqual(results, [])
        self.assertEqual(len(errors), 1)
        self.assertIsInstance(errors[0], SchedulerError)
        self.assertIn(original_error, str(errors[0]))
        self.assertEqual([row["outcome"] for row in calls], ["completed", "completed"])


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "subprocess",
    "subjects": [
        "kaizen_components.reprose_engine.coordination.runner_protocol",
        "kaizen_components.reprose_engine.coordination.scheduler",
        "kaizen_components.reprose_engine.coordination.scheduler_run",
        "kaizen_components.reprose_engine.coordination.scheduler_settings",
        "kaizen_components.reprose_engine.coordination.scheduler_teardown",
        "kaizen_components.reprose_engine.database.controllers",
        "kaizen_components.reprose_engine.database.tasks",
    ],
}


if __name__ == "__main__":
    unittest.main()
