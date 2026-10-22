"""Run one continuous scheduler run, or a single-file run, to a terminal controller state.

Every run goes through the database scheduler; a single-file run is a one-worker run that makes one claim
(``max_files=1``). A direct controller joins its own row when the run starts and ends it with the run's stop reason
when the run ends, once its runners are proven stopped. A joined controller's row is its caller's. A controller with a
provider gives its scheduler a factory of model callers, so its workers also run the campaign's conformance steps; a
controller with a custom runner command has no provider, and its workers author files only.
"""

from __future__ import annotations

import threading
from typing import Any, Callable, Mapping, TYPE_CHECKING

from kaizen_components.paths import shown_error

from .controller_bounds import MAX_ACTIVE_CLAIMS, ControllerError
from .controller_files import _now
from .controller_results import recorded_result as _recorded_result
from .controller_results import run_end
from .controller_results import scheduler_failure_result as _scheduler_failure_result
from .controller_results import scheduler_terminal_state

if TYPE_CHECKING:
    from kaizen_components.reprose_engine.monitor.campaign_controller_shared import ReproseControllerShared
else:
    ReproseControllerShared = object


class RunExecution(ReproseControllerShared):
    """Own the worker thread that carries one scheduler run to completion."""

    def start_one(
        self,
        *,
        should_stop: Callable[[], bool] | None = None,
        max_files: int | None = None,
    ) -> dict[str, Any]:
        """Start one continuous scheduler run and return the controller's state.

        The run's workers claim until the shard has no work left, ``should_stop`` answers true, ``max_files``
        claims were made, a drain or stop lands or the controller backs off too often. A single-file run is
        ``max_files=1`` with one worker. A start that fails after the checks closes the controller.
        """

        if max_files is not None and (type(max_files) is not int or max_files < 1):
            raise ControllerError("max_files must be a positive integer")
        with self._lock:
            if self._worker is not None and self._worker.is_alive():
                raise ControllerError("one run is already active")
            retained = self._scheduler
            if retained is not None:
                try:
                    cleanup_proven = getattr(retained, "cleanup_proven") is True
                except Exception as exc:
                    raise ControllerError(
                        f"previous scheduler cleanup proof failed: {shown_error(exc)}"
                    ) from exc
                if not cleanup_proven:
                    raise ControllerError("previous scheduler cleanup remains unproven")
            if not self._state.get("launch_allowed"):
                raise ControllerError("future launches are paused")
            self._run_max_files = max_files
        try:
            self._admit_runner()
            return self._start_scheduler_run(should_stop)
        except BaseException as primary:
            self._rollback_start(primary)
            raise

    def _rollback_start(self, primary: BaseException) -> None:
        self._done.set()
        try:
            self.close()
        except BaseException as cleanup:  # noqa: BLE001 - preserve the startup failure
            primary.add_note(
                f"controller startup cleanup failed: {type(cleanup).__name__}: {shown_error(cleanup)}"
            )

    def _caller_factory(self) -> Callable[[], Any] | None:
        """A factory of the model callers this controller's workers run conformance steps with: its provider, the
        current settings, its campaign, whose work folder keeps the call archives, and its database. None for a
        controller without a provider."""

        if self.provider is None or self.campaign_id is None or self.controller_id is None:
            return None
        from .. import campaign_layout
        from ..conformance.provider import ModelCaller
        from ..settings import load_settings
        provider, campaign_id, controller_id = self.provider, self.campaign_id, self.controller_id
        database, folder, settings = self.database, campaign_layout.pair_for(campaign_id).work_folder, load_settings()
        model, effort = self._controller_overrides
        return lambda: ModelCaller(folder, campaign_id=campaign_id, controller_id=controller_id, provider=provider,
                                   settings=settings, database=database, review_model=model, review_effort=effort)

    def _start_scheduler_run(self, should_stop: Callable[[], bool] | None) -> dict[str, Any]:
        """Make the run's scheduler, open a direct controller's row and start the run's thread."""

        if self.runner_command is None:
            raise ControllerError("no runner is configured; monitor-only mode is active")
        assert self.controller_id is not None  # a controller given a runner command names itself when it is made
        from ..coordination.scheduler import ReproseScheduler
        from ..coordination.scheduler_settings import SchedulerSettings

        runner = self._runner_resolved
        scheduler = ReproseScheduler(
            self.root,
            self.runner_command,
            controller_id=self.controller_id,
            settings=SchedulerSettings(workers=self.workers, task_timeout=self.task_timeout),
            on_event=self._on_scheduler_event,
            on_result=self._controller_result,
            runner_model=None if runner is None else runner.runner_model,
            runner_effort=None if runner is None else runner.runner_effort,
            database=self.database,
            caller_factory=self._caller_factory(),
        )
        self._open_row()
        with self._lock:
            self._scheduler = scheduler
            self._run_should_stop = lambda: self._stop_before_claim(should_stop)
            self._worker_error = None
        self._done.clear()
        self._update(
            status="running",
            phase="scheduler/start",
            runner_validated=True,
            current_rel=None,
            spans_processed=0,
            spans_total=0,
            active_claims=[],
            active_claims_omitted=0,
            last_result=None,
        )
        self._worker = threading.Thread(
            target=self._run_scheduler,
            name="reprose-scheduler-run",
            daemon=False,
        )
        self._worker.start()
        return self.snapshot()

    def _run_end(self, result: Mapping[str, Any]) -> str:
        """The stop reason a run ends a direct controller's row with: a stop the ticker saw, the supervisor's own
        stop, or the run's named end."""

        with self._lock:
            stopped = self._row_stop
            supervisor = self._ai_state.get("stop_reason")
        return stopped or supervisor or run_end(result)

    def _run_scheduler(self) -> None:
        interrupt: BaseException | None = None
        reason = "run-failed"
        try:
            scheduler = self._scheduler
            if scheduler is None:
                raise ControllerError("scheduler was not initialized")
            result = scheduler.run(
                should_stop=self._run_should_stop,
                max_files=self._run_max_files,
            )
            active = scheduler.active_claims()
            status, phase = scheduler_terminal_state(result)
            self._update(
                status=status,
                phase=phase,
                **self._call_activity(),
                active_claims=active[:MAX_ACTIVE_CLAIMS],
                active_claims_omitted=max(0, len(active) - MAX_ACTIVE_CLAIMS),
                last_result=_recorded_result(result),
            )
            reason = self._run_end(result)
        except Exception as exc:
            try:
                self._update(
                    status="recovery-required",
                    phase="scheduler/error",
                    **self._call_activity(),
                    last_result=_scheduler_failure_result(self._scheduler, exc),
                )
                self._event(shown_error(exc), event_type="scheduler/error")
            except BaseException as reporting_error:  # noqa: BLE001 - signal waiter
                reporting_error.add_note(
                    "scheduler failure publication masked: "
                    f"{type(exc).__name__}: {shown_error(exc)}"
                )
                interrupt = reporting_error
        except BaseException as exc:
            interrupt = exc
            reason = "interrupted"
            try:
                self._update(
                    status="recovery-required",
                    phase="scheduler/interrupted",
                    **self._call_activity(),
                    last_result=_scheduler_failure_result(self._scheduler, exc),
                )
                self._event(shown_error(exc), event_type="scheduler/error")
            except BaseException as reporting_error:  # noqa: BLE001 - preserve interrupt
                exc.add_note(
                    "scheduler interrupt publication failed: "
                    f"{type(reporting_error).__name__}: {shown_error(reporting_error)}"
                )
        finally:
            scheduler = self._scheduler
            proof_error: BaseException | None = None
            try:
                proven = (
                    scheduler is not None
                    and getattr(scheduler, "cleanup_proven") is True
                )
            except BaseException as exc:  # noqa: BLE001 - retain scheduler and finish thread
                proven = False
                proof_error = exc
            if proven:
                self._scheduler = None
            else:
                cleanup_problem = "scheduler cleanup remains unproven"
                if proof_error is not None:
                    cleanup_problem = (
                        "scheduler cleanup proof failed: "
                        f"{type(proof_error).__name__}: {proof_error}"
                    )
                    if not isinstance(proof_error, Exception):
                        if interrupt is None:
                            interrupt = proof_error
                        elif proof_error is not interrupt:
                            interrupt.add_note(cleanup_problem)
                current = self.snapshot().get("last_result")
                cleanup_result = dict(current) if isinstance(current, Mapping) else {}
                cleanup_result.update(
                    outcome="error", cleanup_proven=False, cleanup_error=cleanup_problem
                )
                cleanup_result.setdefault("error", cleanup_problem)
                cleanup_result.setdefault("recorded_at", _now())
                try:
                    self._update(
                        status="recovery-required",
                        phase="scheduler/cleanup-unproven",
                        **self._call_activity(),
                        last_result=cleanup_result,
                    )
                    self._event(cleanup_problem, event_type="scheduler/error")
                except BaseException as reporting_error:  # noqa: BLE001 - signal waiter
                    if interrupt is None:
                        interrupt = reporting_error
                    else:
                        interrupt.add_note(
                            "scheduler cleanup publication failed: "
                            f"{type(reporting_error).__name__}: {shown_error(reporting_error)}"
                        )
            try:
                row_problem = self._finish_row(reason, proven=proven)
                if row_problem is not None:
                    self._event(row_problem, event_type="controller/row-unrecorded")
            except BaseException as row_error:  # noqa: BLE001 - the waiter must still be released
                if interrupt is None:
                    interrupt = row_error
                else:
                    interrupt.add_note(
                        f"controller row end failed: {type(row_error).__name__}: {shown_error(row_error)}"
                    )
            with self._lock:
                self._worker_error = interrupt
            self._done.set()
        if interrupt is not None:
            raise interrupt.with_traceback(interrupt.__traceback__)
