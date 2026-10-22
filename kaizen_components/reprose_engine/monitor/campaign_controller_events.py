"""The event side of the Reprose controller: scheduler events, call activity, the snapshot and the heartbeat.

Every scheduler event updates the controller's state in memory, and the controller's event method records the kinds
the campaign database keeps, such as back-offs and runner restarts, as event rows. The scheduler records each runner
exchange with its usage as a call row, and the transactions that finish tasks record the file results, so nothing
here writes either.
"""

from __future__ import annotations

import json
from typing import Any, Mapping, TYPE_CHECKING

from kaizen_components.json_text import json_text
from .controller_bounds import LIVE_CONTROLLER_STATUSES, MAX_ACTIVE_CLAIMS

if TYPE_CHECKING:
    from kaizen_components.reprose_engine.monitor.campaign_controller_shared import ReproseControllerShared
else:
    ReproseControllerShared = object

# Fields of a scheduler event that never become an event row's facts: its type, the runner's own event and the
# claim row, which the controller's state already shows.
UNRECORDED_FIELDS = ("type", "event", "claim")


class ReproseControllerEventsPart(ReproseControllerShared):
    """The event, call activity, snapshot and heartbeat methods ReproseController inherits."""

    def _call_activity(self) -> dict[str, Any]:
        """Read authoritative call state from the running scheduler, never inferred from claim phases."""

        scheduler = self._scheduler
        if scheduler is None:
            return {"active_calls": 0, "active_workers": 0}
        try:
            activity = scheduler.call_activity()
            return {key: activity[key] for key in ("active_calls", "active_workers")}
        except Exception:
            return {"active_calls": None, "active_workers": None}

    def _on_scheduler_event(self, event: Mapping[str, Any]) -> None:
        """Show one scheduler event in this controller's state and keep it among its events.

        The scheduler is read before this controller's lock is taken, so no thread holds that lock while it waits
        on the scheduler's.
        """

        event_type = str(event.get("type", "scheduler/event"))
        claim = event.get("claim")
        rel = claim.get("rel") if isinstance(claim, Mapping) else event.get("rel")
        scheduler = self._scheduler
        active = scheduler.active_claims() if scheduler is not None else []
        activity = self._call_activity()
        rows = [row for row in active if isinstance(row, Mapping)]
        with self._lock:
            self._update(
                phase=event_type,
                **activity,
                active_claims=active[:MAX_ACTIVE_CLAIMS],
                active_claims_omitted=max(0, len(active) - MAX_ACTIVE_CLAIMS),
                current_rel=rel if isinstance(rel, str) else self._state.get("current_rel"),
                spans_processed=sum(int(row.get("spans_processed", 0)) for row in rows),
                spans_total=sum(int(row.get("spans_total", 0)) for row in rows),
            )
        message = event_type
        if event_type == "scheduler/result":
            findings = event.get("findings")
            finding = findings[0] if isinstance(findings, list) and findings else None
            message = ": ".join(
                str(item)
                for item in (
                    rel,
                    event.get("outcome"),
                    f"attempt {event.get('attempt_count')}"
                    if event.get("attempt_count") is not None
                    else None,
                    event.get("error"),
                    finding,
                )
                if item
            )[:1024]
        elif event.get("error"):
            message = ": ".join(str(item) for item in (event_type, event.get("error")) if item)[:1024]
        self._event(message, event_type=event_type,
                    detail={key: value for key, value in event.items() if key not in UNRECORDED_FIELDS})

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return json.loads(json_text(self._state))

    def heartbeat(self) -> None:
        """Refresh the call activity of a live run in this controller's state; the ticker calls it every beat."""

        activity = self._call_activity()
        with self._lock:
            if self._state.get("status") in LIVE_CONTROLLER_STATUSES:
                self._update(**activity)
