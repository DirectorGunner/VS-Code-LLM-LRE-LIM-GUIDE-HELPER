"""Retain and serialize GUI command ownership independently from campaign actions."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, TYPE_CHECKING
from typing import Callable
from typing import Mapping

from kaizen_components.paths import shown_error
from .controller_bounds import ControllerError
from .monitor_action_worker import ActionResult

if TYPE_CHECKING:
    from kaizen_components.reprose_engine.monitor.monitor_window_shared import ProgressWindowShared
else:
    ProgressWindowShared = object


@dataclass(frozen=True, slots=True)
class _PreparedCampaign:
    reader: Any
    controller: Any
    sample: Any
    action_state: Mapping[str, Any]
    previous: Any
    switching: bool
    runner_error: BaseException | None = None
    state_error: Exception | None = None


class _CleanupRequired(ControllerError):
    """Retain a candidate cleanup that failed before GUI ownership could transfer."""

    def __init__(self, message: str, cleanup: Callable[[], Any]) -> None:
        super().__init__(message)
        self.cleanup = cleanup


def _retained_cleanup(cleanup: Callable[[], Any]) -> Callable[[], Any]:
    """Wrap cleanup so a failed attempt returns its retry ownership to the GUI."""

    def run() -> Any:
        try:
            return cleanup()
        except BaseException as exc:  # noqa: BLE001 - cleanup ownership must survive
            raise _CleanupRequired(shown_error(exc), cleanup) from exc

    return run


class MonitorCommandState(ProgressWindowShared):
    """Own command admission, completion, and retry state for a monitor window."""

    controller: Any
    _deferred_command_cleanups: list[Callable[[], Any]]

    def _set_command_controls(self, enabled: bool) -> None:
        for widget in (
            self.run_button,
            self.pause_button,
            self.resume_button,
            self.stop_button,
            self.found_campaigns,
            self.open_button,
            self.refresh_now,
        ):
            widget.setEnabled(enabled)

    def _show_retained_cleanup(self, detail: str | None = None) -> None:
        self._set_command_controls(False)
        self.refresh_now.setEnabled(True)
        notice = (
            "Campaign cleanup is retained. Use Refresh now or wait for the next "
            "refresh to retry it before other commands."
        )
        self._set_footer(f"{detail} | {notice}" if detail else notice, "danger")

    def _begin_command(
        self,
        kind: str,
        notice: str,
        action: Callable[[], Any],
    ) -> bool:
        if self._closing:
            return False
        if self._deferred_command_cleanups:
            self._set_footer(
                "A retained campaign cleanup must finish before another command; "
                "retrying cleanup now.",
                "warning",
            )
            self.refresh()
            return False
        if self._command_sequence is not None or self._command_worker.busy:
            self._set_footer(
                "A monitor command is already in progress; the new request was not started.",
                "warning",
            )
            return False
        self._observer.invalidate()
        try:
            sequence = self._command_worker.request(kind, action)
        except BaseException as exc:  # noqa: BLE001 - admission failure is visible GUI state
            self._action_error(f"Monitor command was not started: {shown_error(exc)}")
            self.refresh()
            return False
        if sequence is None:
            self._action_error("The monitor command worker is stopped; request not started.")
            return False
        self._command_sequence = sequence
        self._command_kind = kind
        self._command_notice = notice
        self._command_pending_error = None
        self._action_notice = None
        self._set_command_controls(False)
        self._set_footer(notice)
        return True

    def _continue_command(
        self,
        kind: str,
        notice: str,
        action: Callable[[], Any],
    ) -> bool:
        queued = _retained_cleanup(action) if kind == "discard-candidate" else action
        try:
            sequence = self._command_worker.request(kind, queued)
        except BaseException as exc:  # noqa: BLE001 - preserve cleanup ownership
            sequence = None
            if kind != "discard-candidate":
                self._command_pending_error = f"Monitor command was not started: {shown_error(exc)}"
        if sequence is None:
            if kind == "discard-candidate":
                self._deferred_command_cleanups.append(action)
            self._finish_command(
                "Campaign changed, but its previous controller cleanup was not started."
            )
            return False
        self._command_sequence = sequence
        self._command_kind = kind
        self._command_notice = notice
        self._set_command_controls(False)
        self._set_footer(notice)
        return True

    def _finish_command(self, error: str | None = None) -> None:
        if self._command_pending_error is not None:
            error = (
                f"{self._command_pending_error} | {error}"
                if error is not None
                else self._command_pending_error
            )
        self._command_sequence = None
        self._command_kind = None
        self._command_notice = None
        self._command_pending_error = None
        if error is not None:
            self._action_error(error)
        if self._deferred_command_cleanups:
            self._show_retained_cleanup(error)
            return
        self.refresh_now.setEnabled(True)
        self.refresh()

    def _retire_stale_command_result(self, result: ActionResult) -> None:
        if isinstance(result.error, _CleanupRequired):
            self._deferred_command_cleanups.append(result.error.cleanup)
            self._show_retained_cleanup(str(result.error))
            return
        prepared = result.value
        if (
            not isinstance(prepared, _PreparedCampaign)
            or not prepared.switching
            or prepared.controller is self.controller
        ):
            return
        cleanup = prepared.controller.close
        try:
            sequence = self._command_worker.request(
                "discard-candidate", _retained_cleanup(cleanup)
            )
        except BaseException:  # noqa: BLE001 - retain exact cleanup for a later retry
            sequence = None
        if sequence is None:
            self._deferred_command_cleanups.append(cleanup)
            self._show_retained_cleanup("Stale campaign cleanup was not started")
            return
        if self._command_sequence is None:
            self._command_sequence = sequence
            self._command_kind = "discard-candidate"
            self._command_notice = "Discarding a stale campaign selection..."
            self._set_command_controls(False)
            self._set_footer(self._command_notice)

    def _resume_deferred_command_cleanups(self) -> None:
        retained = []
        last_sequence = None
        for cleanup in self._deferred_command_cleanups:
            try:
                sequence = self._command_worker.request(
                    "discard-candidate", _retained_cleanup(cleanup)
                )
            except BaseException:  # noqa: BLE001 - cleanup ownership must survive admission
                sequence = None
            if sequence is None:
                retained.append(cleanup)
            else:
                last_sequence = sequence
        self._deferred_command_cleanups[:] = retained
        if last_sequence is not None:
            self._command_sequence = last_sequence
            self._command_kind = "discard-candidate"
            self._command_notice = "Discarding stale campaign selections..."
            self._set_command_controls(False)
            self._set_footer(self._command_notice)
        elif retained:
            self._show_retained_cleanup("Campaign cleanup retry was not started")


__all__ = (
    "MonitorCommandState",
    "_CleanupRequired",
    "_PreparedCampaign",
    "_retained_cleanup",
)
