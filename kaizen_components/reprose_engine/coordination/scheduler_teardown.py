"""Bounded cancellation and cleanup for scheduler-owned lanes."""

from __future__ import annotations

import threading
import time
from typing import Any, Sequence, TYPE_CHECKING

from kaizen_components.paths import shown_error
from . import runner_cleanup
from .runner_protocol import RunnerProtocolClient
from .scheduler_settings import SchedulerError

if TYPE_CHECKING:
    from kaizen_components.reprose_engine.coordination.scheduler_shared import ReproseSchedulerShared
else:
    ReproseSchedulerShared = object


def _prefer_interrupt(
    primary: BaseException | None,
    candidate: BaseException,
    findings: list[str],
    label: str,
) -> BaseException:
    if primary is None:
        return candidate
    if not isinstance(candidate, Exception) and isinstance(primary, Exception):
        candidate.add_note(f"earlier {label}: {type(primary).__name__}: {primary}")
        return candidate
    if candidate is not primary:
        findings.append(f"{label}: {type(candidate).__name__}: {candidate}")
    return primary


class SchedulerTeardown(ReproseSchedulerShared):
    """Mixin that retains any scheduler client or worker lacking exit proof, and reports a model caller whose
    provider was not proven stopped."""

    _lock: threading.RLock
    _stop: threading.Event
    stop_reason: str
    _active: dict[str, Any]
    _callers: dict[str, Any]
    _clients: dict[str, RunnerProtocolClient]
    _threads: list[threading.Thread]

    @property
    def cleanup_proven(self) -> bool:
        """Whether every runner and worker is proven stopped and every model caller's provider too."""

        with self._lock:
            callers = list(self._callers.values())
            return not self._clients and not self._threads and all(
                getattr(caller, "cleanup_proven", False) is True for caller in callers)

    def _finish_run_cleanup(
        self,
        primary: BaseException | None,
        clients: Sequence[tuple[str, RunnerProtocolClient]],
        threads: Sequence[threading.Thread],
    ) -> None:
        problems: list[str] = []
        cleanup_error: BaseException | None = None
        try:
            problems.extend(
                self._teardown(clients, threads, deadline=time.monotonic() + 6.0)
            )
        except BaseException as exc:  # noqa: BLE001 - reported below with every finding
            cleanup_error = exc
        detail = "; ".join(problems)
        if primary is not None:
            if cleanup_error is not None:
                winner = _prefer_interrupt(
                    primary,
                    cleanup_error,
                    problems,
                    "scheduler run failed before teardown",
                )
                if winner is not primary:
                    if problems:
                        winner.add_note(
                            "scheduler teardown findings: " + "; ".join(problems)
                        )
                    raise winner.with_traceback(winner.__traceback__)
            if problems:
                primary.add_note("scheduler teardown: " + "; ".join(problems))
            return
        if cleanup_error is not None:
            if detail:
                cleanup_error.add_note("scheduler teardown findings: " + detail)
            raise cleanup_error.with_traceback(cleanup_error.__traceback__)
        if problems:
            raise SchedulerError("scheduler teardown: " + detail)

    def _teardown(
        self,
        clients: Sequence[tuple[str, RunnerProtocolClient]],
        threads: Sequence[threading.Thread],
        *,
        deadline: float,
    ) -> tuple[str, ...]:
        problems: list[str] = []
        interrupt: BaseException | None = None
        try:
            client_report = runner_cleanup.close_clients(clients)
        except BaseException as exc:  # noqa: BLE001 - worker proof must still run
            client_report = runner_cleanup.ClientCleanup(
                frozenset(worker_id for worker_id, _ in clients), ()
            )
            problems.append(f"client cleanup phase failed: {type(exc).__name__}: {shown_error(exc)}")
            if not isinstance(exc, Exception):
                interrupt = exc
        try:
            thread_report = runner_cleanup.join_threads(threads, deadline=deadline)
        except BaseException as exc:  # noqa: BLE001 - retain every worker reference
            thread_report = runner_cleanup.ThreadCleanup(tuple(threads), ())
            problems.append(f"worker proof phase failed: {type(exc).__name__}: {shown_error(exc)}")
            if interrupt is None and not isinstance(exc, Exception):
                interrupt = exc
        if interrupt is None:
            interrupt = client_report.interrupt or thread_report.interrupt
        with self._lock:
            for worker_id, _ in clients:
                if worker_id not in client_report.unresolved:
                    self._clients.pop(worker_id, None)
            self._threads = list(thread_report.live)
        findings = (*problems, *client_report.problems, *thread_report.problems)
        if interrupt is not None:
            if findings:
                interrupt.add_note("scheduler teardown findings: " + "; ".join(findings))
            raise interrupt.with_traceback(interrupt.__traceback__)
        return findings

    def stop(self) -> None:
        """Stop claiming and cancel every runner task and model call in flight."""

        with self._lock:
            if self.stop_reason in ("complete", "set-aside"):
                self.stop_reason = "stopped"
            self._stop.set()
            active = list(self._active.values())
            clients = dict(self._clients)
            callers = dict(self._callers)
        problems: list[str] = []
        interrupt: BaseException | None = None
        for task in active:
            if task.task_id is None:
                continue
            client = clients.get(task.worker_id)
            if client is None:
                continue
            try:
                client.cancel(task.task_id)
            except BaseException as exc:  # noqa: BLE001 - attempt every cancellation
                if not isinstance(exc, Exception) and interrupt is None:
                    interrupt = exc
                else:
                    problems.append(f"{task.worker_id} cancellation failed: {shown_error(exc)}")
        for worker_id, caller in callers.items():
            try:
                caller.cancel()
            except BaseException as exc:  # noqa: BLE001 - attempt every cancellation
                if not isinstance(exc, Exception) and interrupt is None:
                    interrupt = exc
                else:
                    problems.append(f"{worker_id} model call cancellation failed: {shown_error(exc)}")
        if interrupt is not None:
            if problems:
                interrupt.add_note("scheduler cancellation findings: " + "; ".join(problems))
            raise interrupt.with_traceback(interrupt.__traceback__)
        if problems:
            raise SchedulerError("; ".join(problems))

    def abort(self, *, grace: float = 5.0) -> None:
        """Cancel normally, then prove every transport and worker has stopped."""

        if grace < 0:
            raise ValueError("grace must be nonnegative")
        primary: BaseException | None = None
        problems: list[str] = []
        deadline = time.monotonic() + grace
        try:
            self.stop()
            while self.active_claims() and time.monotonic() < deadline:
                time.sleep(min(0.05, max(0.0, deadline - time.monotonic())))
        except BaseException as exc:
            primary = exc
        with self._lock:
            clients = list(self._clients.items())
            threads = list(self._threads)
        try:
            problems.extend(self._teardown(clients, threads, deadline=deadline + 1.0))
        except BaseException as exc:  # noqa: BLE001 - reported below with every finding
            primary = _prefer_interrupt(
                primary, exc, problems, "scheduler teardown failed"
            )
        if problems:
            detail = "scheduler abort teardown: " + "; ".join(problems)
            if primary is not None:
                primary.add_note(detail)
            elif primary is None:
                raise SchedulerError(detail)
        if primary is not None:
            raise primary.with_traceback(primary.__traceback__)


__all__ = ["SchedulerTeardown"]
