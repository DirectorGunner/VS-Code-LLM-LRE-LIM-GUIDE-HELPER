"""Validate negotiated provider-call transitions independently of task retirement."""

from __future__ import annotations

from typing import Any, Mapping


CAPABILITY = "live-calls-v1"


def live_call_error(value: Any) -> str | None:
    if not isinstance(value, Mapping) or set(value) != {"id", "state"}:
        return "task/progress live_call must contain id and state"
    if type(value["id"]) is not str or not value["id"] or len(value["id"]) > 128:
        return "task/progress live_call id is invalid"
    if type(value["state"]) is not str or value["state"] not in {"active", "idle", "unknown"}:
        return "task/progress live_call state is invalid"
    return None


class CallActivity:
    """One sequential runner's observation; unknown survives task completion."""

    def __init__(self) -> None:
        self.supported = False
        self.state = "unknown"
        self.call_id: str | None = None
        self.task_id: str | None = None
        self.seen: set[str] = set()

    def ready(self, capabilities: frozenset[str]) -> None:
        self.supported = CAPABILITY in capabilities
        self.state = "idle" if self.supported else "unknown"

    def accept(self, event: Mapping[str, Any]) -> str | None:
        kind = event["type"]
        if "live_call" in event and not self.supported:
            return "runner did not advertise live-calls-v1"
        if not self.supported:
            return None
        if kind == "task/started":
            if self.task_id is not None or self.state != "idle":
                return "task/started conflicts with unfinished call evidence"
            self.task_id = event["task_id"]
            self.call_id = None
            self.seen.clear()
            return None
        if kind in {"task/completed", "task/interrupted", "task/failed"}:
            if self.state == "active":
                return "runner task ended without provider-call exit evidence"
            self.task_id = None
            return None
        call = event.get("live_call")
        if call is None:
            return None
        if self.task_id != event["task_id"]:
            return "provider-call event precedes task/started"
        call_id, state = call["id"], call["state"]
        if state == "active":
            if self.state != "idle" or call_id in self.seen:
                return "provider-call start is duplicated or out of order"
            self.seen.add(call_id)
        elif state == "idle":
            if self.state != "active" or call_id != self.call_id:
                return "provider-call end does not match its active call"
        elif self.state == "idle":
            if call_id in self.seen:
                return "provider-call uncertainty reuses a finished call"
            self.seen.add(call_id)
        elif self.state != "active" or call_id != self.call_id:
            return "provider-call uncertainty does not match its active call"
        self.state, self.call_id = state, call_id
        return None

    def snapshot(self, active_workers: int, *, failed: bool, absent: bool) -> dict[str, Any]:
        if absent:
            return {"active_calls": 0, "active_workers": 0}
        calls = None if failed or self.state == "unknown" else int(self.state == "active")
        return {"active_calls": calls, "active_workers": active_workers}
