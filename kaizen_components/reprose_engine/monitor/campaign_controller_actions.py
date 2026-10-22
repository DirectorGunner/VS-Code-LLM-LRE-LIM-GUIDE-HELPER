"""The actions of the Reprose controller: runner validation, launch pausing and resumption, draining, stopping,
waiting and the closed state.

A drain marks the controller's row draining, so status shows it while the files in flight finish. A direct
controller's run then ends its row with the run's stop reason, ``stopped`` after a drain or a stop.
"""

from __future__ import annotations

from typing import Any, TYPE_CHECKING

from kaizen_components.paths import shown_error
from ..database import controllers
from ..database.connection import DatabaseError
from .controller_bounds import ControllerError

if TYPE_CHECKING:
    from kaizen_components.reprose_engine.monitor.campaign_controller_shared import ReproseControllerShared
else:
    ReproseControllerShared = object


class ReproseControllerActionsPart(ReproseControllerShared):
    """The runner and lifecycle actions ReproseController inherits."""

    def validate_runner(self, timeout: float = 10.0) -> frozenset[str]:
        """Admit the runner and the supervisor without starting a run, and close the controller when admission
        fails.

        The scheduler checks every worker's runner handshake before its first claim, so no probe runner starts here.
        """

        try:
            self._admit_runner()
        except BaseException as exc:
            self._rollback_start(exc)
            raise
        self._update(
            status="idle",
            phase="scheduler-ready",
            runner_validated=True,
            **self._call_activity(),
        )
        return frozenset()

    def pause_next_launch(self) -> dict[str, Any]:
        self._update(launch_allowed=False)
        self._event("future launches paused; active task is unchanged")
        return self.snapshot()

    def resume_launches(self) -> dict[str, Any]:
        self._update(launch_allowed=True)
        self._event("future launches enabled")
        return self.snapshot()

    def drain(self) -> dict[str, Any]:
        """Stop claiming new files; files in flight finish and the run then ends. The controller's row shows the
        drain, and a refused row write is kept as an event."""

        self._update(launch_allowed=False)
        scheduler = self._scheduler
        if scheduler is None:
            self._event("no scheduler run to drain")
            return self.snapshot()
        scheduler.drain()
        if self._has_row() and self.controller_id is not None:
            try:
                controllers.set_draining(self.controller_id, path=self.database)
            except DatabaseError as exc:
                self._event(f"controller row was not marked draining: {shown_error(exc)}",
                            event_type="controller/row-unrecorded")
        self._update(status="draining", phase="scheduler/drain")
        self._event("drain requested; in-flight files finish, no new claims")
        return self.snapshot()

    def stop_current(self) -> dict[str, Any]:
        """Stop the run now: every file in flight is cancelled and returns to ready, and the supervisor stops."""

        self._stop_controller_ai()
        self._update(launch_allowed=False)
        scheduler = self._scheduler
        if scheduler is None:
            self._event("no run to stop")
            return self.snapshot()
        scheduler.stop()
        self._update(status="stopping", phase="scheduler/stop")
        self._event("scheduler stop requested; waiting for worker terminals")
        return self.snapshot()

    def wait(self, timeout: float | None = None) -> dict[str, Any]:
        if self._worker is not None and not self._done.wait(timeout):
            raise ControllerError("controller wait timed out before a terminal state")
        with self._lock:
            worker_error = self._worker_error
        if worker_error is not None:
            raise worker_error.with_traceback(worker_error.__traceback__)
        return self.snapshot()

    def _publish_closed(self) -> None:
        """Show a clean close without replacing any run's verdict."""

        activity = self._call_activity()
        with self._lock:
            if self.runner_command is None:
                return
            self._update(**activity)
            if self._state.get("status") in {"unvalidated", "idle", "starting", "waiting"}:
                self._update(status="stopped", phase="controller/closed")
