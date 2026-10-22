"""The run of the Reprose scheduler: one claimed task through its runner client, or one conformance step through the
pipeline with the worker's model caller, the workers that run until the shard has no work left, and the drain that
ends claiming."""

from __future__ import annotations

import threading
from typing import Any, TYPE_CHECKING
from typing import Callable
from uuid import uuid4

from kaizen_components.paths import shown_error
from ..campaign import current_engine
from ..database import tasks
from ..database.connection import DatabaseError
from ..verification.fidelity_contract import FidelityUnavailable
from .runner_protocol import RunnerProtocolClient, RunnerProtocolError
from .scheduler_settings import ClaimedTask, LeaseLost, SchedulerError

if TYPE_CHECKING:
    from kaizen_components.reprose_engine.coordination.scheduler_shared import ReproseSchedulerShared
else:
    ReproseSchedulerShared = object


class SchedulerRunPart(ReproseSchedulerShared):
    """The task run, the worker run and the drain that ReproseScheduler inherits."""

    def _run_step(self, task: ClaimedTask) -> None:
        """Run one claimed conformance step through the pipeline with this worker's model caller, and record its
        outcome as the result a file's would be: done is completed, a rejected answer is rejected, a step set aside
        is rejected and set aside, a release for the provider or the environment is an environment failure, and a
        cancelled step is interrupted and requeued."""

        from ..conformance import pipeline
        if self._stop.is_set():
            self._release(task, environment=False, reason="scheduler-stopped-before-step")
            self._record_result(task, "interrupted", requeued=True)
            return
        with self._lock:
            caller = self._callers.get(task.worker_id)
        task.state = "running"
        try:
            outcome = pipeline.run(task.record, task.holder, caller, path=self.database)
        except tasks.TaskRefused as exc:
            if exc.reason != "follow":
                self._record_result(task, "lost", error=shown_error(exc))
                return
            # The step's own follow-up was refused, a defect of the step, so it is set aside like one.
            problem = {"code": "follow", "detail": shown_error(exc)[:2000]}
            try:
                tasks.set_aside(task.record.task_id, task.holder, problem, path=self.database)
            except DatabaseError as unrecorded:
                self._emit("scheduler/set-aside-unrecorded", rel=task.rel, error=shown_error(unrecorded))
            self._record_result(task, "rejected", findings=[f"follow: {problem['detail']}"], set_aside=True)
            return
        except DatabaseError as exc:
            self._release(task, environment=True, reason=shown_error(exc)[:512])
            self._record_result(task, "environment", error=shown_error(exc))
            return
        state, problem = outcome["outcome"], f"{outcome.get('code')}: {outcome.get('detail')}"
        if outcome.get("code") in {"engine_changed", "provider_unavailable", "provider_cleanup"}:
            with self._lock:
                self.stop_reason = "blocked"
                self._drain.set()
            self._emit("scheduler/conformance-unavailable", rel=task.rel, error=problem)
        task.state = state
        if state == "done":
            self._record_result(task, "completed")
        elif state in ("rejected", "set_aside"):
            self._record_result(task, "rejected", findings=[problem], set_aside=state == "set_aside")
        elif outcome.get("code") == "cancelled":
            self._record_result(task, "interrupted", requeued=True)
        else:
            self._record_result(task, "environment", error=problem)

    def _run_task(self, client: RunnerProtocolClient, task: ClaimedTask) -> None:
        if task.record.kind != "author":
            self._run_step(task)
            return
        try:
            if self._stop.is_set():
                self._release(task, environment=False, reason="scheduler-stopped-before-submit")
                self._record_result(task, "interrupted", requeued=True)
                return
            self._reauthenticate_campaign()
            saved = current_engine.saved_patches(task.record, task.packet)
            if saved is not None or not task.packet["spans"]:
                task.execution_id = f"engine-zero-{uuid4().hex}"
                task.task_id = f"engine-zero-{uuid4().hex}"
                task.attempt_count = 1
                task.state = "running"
                self._emit("scheduler/candidate-recheck", rel=task.rel, patches=len(saved or []))
                self._resolve_task(client, task, {"type": "task/completed", "patches": saved or []})
                return
            terminal = self._exchange(client, task)
            self._resolve_task(client, task, terminal)
        except LeaseLost as exc:
            self._record_result(task, "lost", error=shown_error(exc))
        except current_engine.EngineChanged as exc:
            with self._lock:
                self.stop_reason = "blocked"
                self._drain.set()
            self._release(task, environment=False, reason=shown_error(exc))
            self._record_result(task, "interrupted", error=shown_error(exc), requeued=True)
        except FidelityUnavailable as exc:
            with self._lock:
                self.stop_reason = "blocked"
                self._drain.set()
            self._emit("scheduler/fidelity-unavailable", rel=task.rel, error=shown_error(exc),
                       required_action="Resolve the reviewer failure before explicitly restarting the run")
            self._release(task, environment=True, reason=shown_error(exc)[:512])
            task.state = "released"
            self._record_result(task, "environment", error=shown_error(exc), requeued=True)
        except Exception as exc:
            if task.result_recorded:
                return
            # A runner that timed out may still be working, and one that failed cannot take another task, so its
            # worker closes it and starts a new one before the next claim. Only this task returns to ready.
            if client.failure is not None or isinstance(exc, RunnerProtocolError):
                try:
                    self._retire_client(task.worker_id, client)
                except Exception as cleanup:  # noqa: BLE001 - the task outcome is still recorded
                    exc.add_note(f"runner retirement failed: {type(cleanup).__name__}: {shown_error(cleanup)}")
            self._release(task, environment=True, reason=shown_error(exc)[:512])
            self._record_result(task, "environment", error=shown_error(exc))

    def run(
        self,
        *,
        max_files: int | None = None,
        should_stop: Callable[[], bool] | None = None,
    ) -> dict[str, Any]:
        """Work the shard's tasks with every worker until none is left, the claim limit, a stop or the back-off limit.

        ``max_files`` bounds how many claims the run makes. ``should_stop`` is asked by each worker before it
        claims, so a stop lands at the next claim while every in-flight file finishes normally. Every worker's
        runner, and with a caller factory its model caller, is made before the first claim, so one that cannot be
        made fails the run at once.
        """

        if self._started:
            raise SchedulerError("a scheduler instance runs at most once")
        self._started = True
        if max_files is not None and max_files < 1:
            raise SchedulerError("max_files must be at least 1")
        self._limit = max_files
        self._should_stop = should_stop
        clients: list[tuple[str, RunnerProtocolClient]] = []
        threads: list[threading.Thread] = []
        run_error: BaseException | None = None
        try:
            clients = self._make_clients()
            factory = self.caller_factory
            if factory is not None:
                callers = {worker_id: factory() for worker_id, _client in clients}
                with self._lock:
                    self._callers = callers
            for index, (worker_id, _client) in enumerate(clients):
                thread = threading.Thread(
                    target=self._worker_entry,
                    args=(index, worker_id),
                    name=f"reprose-{worker_id}",
                    daemon=False,
                )
                threads.append(thread)
                with self._lock:
                    self._threads = list(threads)
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            if any(thread.is_alive() for thread in threads):
                raise SchedulerError("scheduler worker failed to stop")
            self._retry_stranded()
            self._raise_terminal_failures()
        except BaseException as exc:
            run_error = exc
            raise
        finally:
            with self._lock:
                owned_clients = list(self._clients.items())
            self._finish_run_cleanup(run_error, owned_clients, threads)
        with self._lock:
            claimed, completed = self._claimed_total, self._completed_total
            stop_reason = self.stop_reason
            stranded = [task.rel for task in self._stranded]
        return {
            "schema_version": 1,
            "kind": "reprose-scheduler-run",
            "workers": self.settings.workers,
            "claimed": claimed,
            "completed": completed,
            "stop_reason": stop_reason,
            "results": self.recent_results(),
            "backoffs": self._backoffs,
            "restarts": self._restarts,
            "stranded": stranded,
        }

    def drain(self) -> None:
        """Stop claiming; every in-flight file finishes and the run then returns."""

        with self._lock:
            if not self._drain.is_set() and self.stop_reason in ("complete", "set-aside"):
                self.stop_reason = "stopped"
        self._drain.set()
