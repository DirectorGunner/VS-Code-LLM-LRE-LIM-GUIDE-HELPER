"""The steps of a cooperative campaign join: the join state with its record output, the heartbeat ticker that renews
the controller's row and its workers' task leases, reads stop requests and checks for tool drift, and the supervision
and failed-run stops, plus the controller stop, the run summary and the timestamp they share.

A file result becomes an event in the campaign database inside the transaction that records it, so the join state
only shows results to its caller.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable, Mapping, NoReturn

from kaizen_components.paths import shown_error, shown_path
from ..database import controllers
from ..database.connection import DatabaseError
from ..settings import EngineSettings

if TYPE_CHECKING:
    from ..monitor.campaign_controller import ReproseController

# The fields of a scheduler result row that a shown result record carries.
RESULT_KEYS = (
    "rel", "worker_id", "outcome", "task", "attempt_count", "findings", "error", "requeued", "verdicts", "set_aside",
    "retryable",
)


class ControllerStop(RuntimeError):
    """End one controller's join with a named reason and the detail its end record carries."""

    def __init__(self, reason: str, detail: dict[str, Any] | None = None) -> None:
        super().__init__(reason)
        self.reason = reason
        self.detail = detail or {}


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def run_summary(value: Any) -> dict[str, Any]:
    """A run result without its per-file rows, which the campaign database keeps as events."""

    if not isinstance(value, Mapping):
        return {}
    return {key: item for key, item in value.items() if key != "results"}


@dataclass(slots=True)
class JoinState:
    """What one join_campaign call shares between its run, its heartbeat ticker and its result callbacks."""

    root: Path
    controller_id: str
    engine: EngineSettings
    tell: Callable[[dict[str, Any]], None]
    check_drift: Callable[[Path], Any]
    database: Path | None = None
    campaign_id: str = ""
    controller: ReproseController | None = None
    stopped: ControllerStop | None = None
    stop_lock: threading.Lock = field(default_factory=threading.Lock)
    tell_lock: threading.Lock = field(default_factory=threading.Lock)

    def record_event(self, record: dict[str, Any]) -> None:
        """Show one record to the caller, whole, though every worker's thread reports results."""

        with self.tell_lock:
            self.tell(record)

    def record_result(self, event: Mapping[str, Any]) -> None:
        """Show one file result as it ends; the transaction that recorded it already wrote its event."""

        self.record_event({
            "event": "result", "ts": _now(), "controller_id": self.controller_id,
            **{key: event[key] for key in RESULT_KEYS if key in event},
        })

    def park(self, stop: ControllerStop) -> None:
        """Keep the first stop that ends this controller; a later one changes nothing."""

        with self.stop_lock:
            if self.stopped is None:
                self.stopped = stop

    def heartbeat(self) -> None:
        """Renew this controller's row and its workers' leases, then check for tool drift.

        A stop request, a drift, a row that is no longer live or a failure parks a stop. Workers in flight keep
        their leases while the controller drains, because the ticker keeps beating until the run ends.
        """

        campaign = shown_path(self.root)
        try:
            beat = controllers.heartbeat(
                self.controller_id, lease_seconds=float(self.engine.stale_seconds), path=self.database,
            )
        except DatabaseError as exc:
            self.park(ControllerStop("heartbeat-failed", {
                "campaign": campaign, "heartbeat_problem": f"{type(exc).__name__}: {shown_error(exc)}",
            }))
        else:
            if beat["state"] not in ("running", "draining"):
                self.park(ControllerStop("heartbeat-failed", {
                    "campaign": campaign, "heartbeat_problem": f"the controller row is {beat['state']}",
                }))
            elif beat["stop_requested"]:
                self.park(ControllerStop("stop-requested", {"campaign": campaign}))
        try:
            self.check_drift(self.root)
        except ControllerStop as stop:
            self.park(stop)
        except Exception as exc:  # noqa: BLE001 - stop claiming before another file starts on an unknown campaign
            self.park(ControllerStop("upkeep-failed", {
                "campaign": campaign, "upkeep_problem": f"{type(exc).__name__}: {shown_error(exc)}",
            }))

    def should_stop(self) -> bool:
        """Asked by every worker before it claims: a parked stop ends claiming."""

        with self.stop_lock:
            return self.stopped is not None

    def tick(self, done: threading.Event) -> None:
        """Beat every ``heartbeat_seconds`` until the run ends, and drain the controller once a stop is parked."""

        drained = False
        while not done.wait(self.engine.heartbeat_seconds):
            self.heartbeat()
            controller = self.controller
            if drained or controller is None or not self.should_stop():
                continue
            try:
                controller.drain()
                drained = True
            except Exception:  # noqa: BLE001 - every worker asks should_stop before its next claim
                pass

    def raise_if_stopped(self) -> None:
        with self.stop_lock:
            stopped = self.stopped
        if stopped is not None:
            raise stopped

    def supervision_stop(
        self, reason: str, ai_state: dict, *, error: str | None = None, last_result: Any = None,
    ) -> NoReturn:
        """End on the supervisor's stop, unless a stop was parked first, which then names the end."""

        with self.stop_lock:
            stopped = self.stopped
        if stopped is not None:
            stopped.detail["ai_controller"] = ai_state
            raise stopped
        raise ControllerStop(reason, {
            "campaign": shown_path(self.root), "ai_controller": ai_state,
            "error": error, "last_result": run_summary(last_result),
        })

    def run_failed(self, error: BaseException, last_result: Any) -> NoReturn:
        """End on a failed run, unless a stop was parked first, which then names the end and carries the error."""

        described = f"{type(error).__name__}: {shown_error(error)}"
        with self.stop_lock:
            stopped = self.stopped
        if stopped is not None:
            stopped.detail.setdefault("error", described)
            raise stopped
        raise ControllerStop("run-failed", {
            "campaign": shown_path(self.root), "error": described, "last_result": run_summary(last_result),
        })
