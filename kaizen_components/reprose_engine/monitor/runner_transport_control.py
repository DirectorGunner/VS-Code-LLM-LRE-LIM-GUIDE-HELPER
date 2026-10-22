"""The control side of the bounded runner transport: cancelling a task, waiting for its terminal event, the captured diagnostics and the proven close."""

from __future__ import annotations

import time
from typing import Any, TYPE_CHECKING
from typing import Callable

from ..coordination import runner_cleanup
from .controller_bounds import ControllerError
from .controller_bounds import PROTOCOL

if TYPE_CHECKING:
    from kaizen_components.reprose_engine.monitor.runner_transport_shared import RunnerClientShared
else:
    RunnerClientShared = object


class RunnerClientControlPart(RunnerClientShared):
    """The cancel, wait, diagnostics and close methods that RunnerClient inherits."""


    def cancel(self, *, execution_id: str, task_id: str) -> None:
        with self._condition:
            binding = self._bindings.get(task_id)
        if binding is None or binding.execution_id != execution_id:
            raise ControllerError(f"cannot cancel unknown or mismatched task: {task_id}")
        self.send(
            {
                "type": "task/cancel",
                "protocol": PROTOCOL,
                "execution_id": execution_id,
                "task_id": task_id,
            }
        )

    def wait_task(
        self,
        task_id: str,
        timeout: float,
        *,
        on_wait: Callable[[], None] | None = None,
        wait_interval: float = 60.0,
    ) -> dict[str, Any]:
        if on_wait is not None and wait_interval <= 0:
            raise ControllerError("wait interval must be positive")
        deadline = time.monotonic() + timeout
        with self._condition:
            if task_id not in self._bindings:
                raise ControllerError(f"unknown or retired task: {task_id}")
        while True:
            with self._condition:
                if self._failure is not None:
                    raise ControllerError(self._failure)
                if task_id in self._terminals:
                    terminal = dict(self._terminals.pop(task_id))
                    self._bindings.pop(task_id, None)
                    self._retire(task_id)
                    return terminal
                if self._closed:
                    raise ControllerError(f"runner closed before terminal event: {task_id}")
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise ControllerError(f"timed out waiting for terminal event: {task_id}")
                self._condition.wait(
                    min(remaining, wait_interval) if on_wait is not None else remaining
                )
            if on_wait is not None:
                try:
                    on_wait()
                except Exception:
                    pass

    def diagnostics(self) -> str:
        return bytes(self._diagnostics).decode("utf-8", errors="replace")

    def close(self, timeout: float = 5.0) -> None:
        with self._cleanup_lock:
            with self._condition:
                if self._cleanup_proven:
                    return
                graceful = (
                    not self._closed and self._ready and self._failure is None
                    and not self._bindings
                    and (not self._call_activity.supported or self._call_activity.state == "idle")
                )
                self._closed = True
                self._condition.notify_all()
            child = self._owned_child
            if child is None:
                with self._condition:
                    self._tree_absent = True
                    self._cleanup_proven = True
                return
            report = runner_cleanup.close_runner(
                child,
                (self._reader, self._stderr_reader),
                timeout=timeout,
                tree_already_absent=self._tree_absent,
                graceful=graceful,
            )
            with self._condition:
                self._tree_absent = self._tree_absent or report.tree_absent
                self._cleanup_findings = tuple(
                    dict.fromkeys((*self._cleanup_findings, *report.problems))
                )
                self._cleanup_proven = (
                    self._tree_absent
                    and report.threads_stopped
                    and report.streams_closed
                )
                if report.normal_close_error is not None and self._failure is None:
                    self._failure = report.normal_close_error
            if report.interrupt is not None:
                if report.problems:
                    report.interrupt.add_note(
                        "runner cleanup findings: " + "; ".join(report.problems)
                    )
                raise report.interrupt.with_traceback(report.interrupt.__traceback__)
            if not self._cleanup_proven:
                problems = list(report.problems)
                if not self._tree_absent:
                    problems.append("runner process tree absence is unproven")
                if not report.threads_stopped:
                    problems.append("runner reader-thread exit is unproven")
                if not report.streams_closed:
                    problems.append("runner stream closure is unproven")
                raise ControllerError("; ".join(dict.fromkeys(problems)))
            if report.normal_close_error is not None:
                raise ControllerError(report.normal_close_error)


__all__ = ("RunnerClientControlPart",)
