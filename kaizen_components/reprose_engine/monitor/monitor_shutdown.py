"""Bounded worker and controller shutdown for the Reprose monitor window."""

from __future__ import annotations

import time
from typing import Any, TYPE_CHECKING

from .monitor_action_worker import ActionResult
from .monitor_cleanup import MonitorCleanupError, cleanup_retryable
from .monitor_command_state import _CleanupRequired
from .monitor_command_state import _PreparedCampaign

if TYPE_CHECKING:
    from kaizen_components.reprose_engine.monitor.monitor_window_shared import ProgressWindowShared
else:
    ProgressWindowShared = object


EXIT_WORKER_TIMEOUT = 5.0


class _ConstructionWorkerError(MonitorCleanupError):
    """Retain a partial window whose worker absence could not be proved."""


class MonitorShutdown(ProgressWindowShared):
    """Close owned GUI workers before releasing campaign controller ownership."""

    def _stop_workers_now(self) -> tuple[bool, bool, bool]:
        """Request worker shutdown and inspect it without waiting on the Qt thread."""

        panel = getattr(self, "conformance_panel", None)
        conformance_stopped = panel.stop(0.0) if panel is not None else True
        return (
            self._observer.stop(0.0) and conformance_stopped,
            self._action_worker.stop(0.0),
            self._command_worker.stop(0.0),
        )

    @staticmethod
    def _active_worker_names(stopped: tuple[bool, bool, bool]) -> list[str]:
        return [
            name
            for name, complete in zip(
                ("observation", "campaign-discovery", "command"),
                stopped,
                strict=True,
            )
            if not complete
        ]

    def _stop_workers_bounded(self, timeout: float) -> tuple[bool, bool, bool]:
        """Stop every worker within one shared bounded deadline."""

        self._stop_workers_now()
        deadline = time.monotonic() + max(0.0, timeout)
        results = []
        for worker in (self._observer, self._action_worker, self._command_worker):
            remaining = max(0.0, deadline - time.monotonic())
            results.append(worker.stop(remaining))
        panel = getattr(self, "conformance_panel", None)
        if panel is not None:
            results[0] = panel.stop(max(0.0, deadline - time.monotonic())) and results[0]
        return results[0], results[1], results[2]

    def _reconcile_completed_commands(self) -> None:
        """Recover cleanup ownership from results queued after the Qt loop stopped."""

        for result in self._command_worker.drain_completed():
            self._reconcile_completed_command(result)
        self._command_sequence = None
        self._command_kind = None
        self._command_notice = None
        self._command_pending_error = None

    def _reconcile_completed_command(self, result: ActionResult) -> None:
        if isinstance(result.error, _CleanupRequired):
            self._deferred_command_cleanups.append(result.error.cleanup)
        prepared = result.value
        if isinstance(prepared, _PreparedCampaign) and prepared.switching:
            if prepared.previous is self.controller:
                self.controller = None
            if prepared.controller is not self.controller:
                self._deferred_command_cleanups.append(prepared.controller.close)
        if result.kind == "close-controller" and result.error is None:
            self.controller = None

    def shutdown_after_event_loop(self, timeout: float = EXIT_WORKER_TIMEOUT) -> None:
        """Prove worker absence, finish retained cleanup, then close the controller."""

        self._closing = True
        view_errors: list[BaseException] = list(getattr(self, "_close_errors", ()))
        if hasattr(self, "refresh_timer"):
            try:
                self.refresh_timer.stop()
            except BaseException as error:  # noqa: BLE001 - cleanup must continue
                view_errors.append(error)
        try:
            self.hide()
        except BaseException as error:  # noqa: BLE001 - cleanup must continue
            view_errors.append(error)
        try:
            stopped = self._stop_workers_bounded(timeout)
        except BaseException as worker_error:
            failure = MonitorCleanupError(
                "GUI event loop ended but worker shutdown raised before absence was proved",
                self,
                retryable=all(
                    cleanup_retryable(item)
                    for item in (*view_errors, worker_error)
                ),
            )
            for error in (*view_errors, worker_error):
                failure.add_note(f"{type(error).__name__}: {error}")
            raise failure from worker_error
        if not all(stopped):
            active = self._active_worker_names(stopped)
            failure = MonitorCleanupError(
                "GUI event loop ended but worker shutdown could not be proved: "
                f"{', '.join(active)}; controller cleanup was refused",
                self,
            )
            for error in view_errors:
                failure.add_note(f"shutdown presentation failed: {error}")
            raise failure
        self._reconcile_completed_commands()
        cleanup_errors = []
        retained = list(self._deferred_command_cleanups)
        self._deferred_command_cleanups.clear()
        for cleanup in retained:
            try:
                cleanup()
            except BaseException as error:  # noqa: BLE001 - ownership must survive failure
                self._deferred_command_cleanups.append(cleanup)
                cleanup_errors.append(error)
        if self.controller is not None:
            try:
                self.controller.close()
            except BaseException as error:  # noqa: BLE001 - report cleanup exactly
                cleanup_errors.append(error)
            else:
                self.controller = None
        if cleanup_errors:
            error = MonitorCleanupError(
                "GUI event loop ended but campaign cleanup failed",
                self,
                retryable=all(
                    cleanup_retryable(item) for item in cleanup_errors
                ),
            )
            for cleanup_error in (*view_errors, *cleanup_errors):
                error.add_note(f"{type(cleanup_error).__name__}: {cleanup_error}")
            raise error
        if view_errors:
            error = MonitorCleanupError(
                "GUI event loop ended but presentation cleanup failed",
                self,
                retryable=all(cleanup_retryable(item) for item in view_errors),
            )
            for view_error in view_errors:
                error.add_note(f"{type(view_error).__name__}: {view_error}")
            raise error

    def closeEvent(self, event: Any) -> None:
        """Honor Close immediately; cleanup runs after the standalone event loop exits."""

        self._closing = True
        event.accept()
        panel = getattr(self, "conformance_panel", None)
        if panel is not None:
            panel.cancel()
        # No worker joins, command admission or process operations belong on this path.
        actions = [self.hide]
        guard = getattr(self, "_exit_guard", None)
        if guard is not None:
            actions.append(guard.arm)
        if hasattr(self, "refresh_timer"):
            actions.append(self.refresh_timer.stop)
        for action in actions:
            try:
                action()
            except BaseException as error:  # noqa: BLE001 - errors cannot veto user close
                self._close_errors.append(error)


__all__ = (
    "EXIT_WORKER_TIMEOUT",
    "MonitorShutdown",
    "_ConstructionWorkerError",
)
