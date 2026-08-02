"""Bounded top-level function fragments for kaizen_components.agent_runs."""

from __future__ import annotations

from ..agent_runs_support import (
    fetch_all,
)
from .lifecycle import (
    find_child_leaks,
)
from .reduction import (
    reduce_run,
)
def session_digest_sections(limit: int = 5) -> dict[str, Any]:
    """R0 orchestration visibility (read-only). Non-terminal runs are recomputed from events for
    accurate open counts; the cached state column only pre-filters the scan. parent_completed_with_
    live_children is the leak canary (should always be 0 once the gate is in force)."""
    # ARC-041: a capability probe run MUST NOT appear in any active-run surface. Its audit rows stay
    # durable in agent_runs/agent_events, but the 'capability_probe' surface is excluded from the R0
    # active list here (the probe already terminalizes itself, but this also hides a mid-probe row).
    rows = fetch_all(
        "SELECT id, task_id, agent_type, surface, created_at FROM agent_runs "
        "WHERE is_test = 0 AND (state IS NULL OR state NOT IN ('completed', 'failed')) "
        "AND surface != 'capability_probe' ORDER BY created_at DESC"
    )
    active: list[dict[str, Any]] = []
    waiting: list[dict[str, Any]] = []
    live_children = 0
    for r in rows:
        state = reduce_run(r[0])
        if state["terminal"]:
            continue
        entry = {
            "id": r[0], "task_id": r[1], "agent_type": r[2], "surface": r[3],
            "open_children": len(state["open_children"]),
            "unresolved_approvals": len(state["unresolved_approvals"]),
            "created_at": r[4],
        }
        active.append(entry)
        live_children += len(state["open_children"])
        if state["unresolved_approvals"]:
            waiting.append(entry)
    leaks = find_child_leaks()
    return {
        "active_agent_runs": active[:limit],
        "waiting_approvals": waiting[:limit],
        "live_children": live_children,
        "parent_completed_with_live_children": leaks["violations"],
        "counts": {
            "agent_runs_active": len(active),
            "agent_runs_waiting_approval": len(waiting),
            "live_children": live_children,
            "parent_completed_with_live_children": leaks["violations"],
        },
    }
