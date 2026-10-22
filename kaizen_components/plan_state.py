"""The state of a plan or research record, derived from the states of its current tasks.

Ready means no task is settled. Progressing means a task is settled and a task is still ready. Implemented means
every task is settled and at least one is completed. Abandoned means every task is abandoned. Completed is written
only by `adapt plan complete`, and abandoned also by `adapt plan abandon`, whatever the tasks hold, so the
derivation leaves those two alone unless work under the record returns it. A revision of the record returns it to
progressing when a task under it is completed or abandoned and to ready otherwise. The record's program follows in
the same write.
"""
from __future__ import annotations

from typing import Any

from kaizen_components.db import now, write_tx
from kaizen_components.plan_cascade_records import update_head_conn
from kaizen_components.plan_task_support import _members, _plan_row
from kaizen_components.planning_support import creator_provenance

_SETTLED = ("completed", "abandoned")
EVERY_TASK_ABANDONED = "every task abandoned"


def derive_plan_state(members: list[dict[str, Any]]) -> tuple[str, str | None] | None:
    """The state and abandon reason the tasks give; None for a record with no task."""

    states = [member["state"] for member in members]
    if not states:
        return None
    if all(state == "abandoned" for state in states):
        return "abandoned", EVERY_TASK_ABANDONED
    if not any(state in _SETTLED for state in states):
        return "ready", None
    if "ready" in states:
        return "progressing", None
    return "implemented", None


def revised_plan_state(members: list[dict[str, Any]]) -> str:
    """The state a revision returns the record to: progressing when a task under it is settled, else ready."""

    return "progressing" if any(member["state"] in _SETTLED for member in members) else "ready"


def _member_states(conn: Any, plan: dict[str, Any]) -> list[dict[str, Any]]:
    """The tasks of the plan's current revision in manifest order, each with its state."""

    states = dict(conn.execute("SELECT id, state FROM tasks WHERE plan_id=?", (plan["id"],)).fetchall())
    return [{**member, "state": states[member["task_id"]]} for member in _members(conn, plan["current_revision_id"])]


def write_plan_state_conn(conn: Any, plan_id: str, created_at: str, provenance: dict[str, Any], *,
                          returned: bool = False, revised: bool = False) -> str:
    """Write the plan's state from its current tasks in the caller's write and answer it.

    returned marks a task added or returned to ready: an implemented, completed, or abandoned plan becomes
    progressing. revised marks a revision of the plan, which writes the revised state and clears the abandonment.
    Without either, a completed or abandoned plan stays as it is. A plan with no task is left as it is."""

    plan = _plan_row(conn, plan_id)
    members = _member_states(conn, plan)
    if not members:
        return plan["state"]
    if revised:
        state, reason = revised_plan_state(members), None
    elif returned and plan["state"] in ("implemented", "completed", "abandoned"):
        state, reason = "progressing", None
    elif plan["state"] in _SETTLED:
        return plan["state"]
    else:
        derived = derive_plan_state(members)
        assert derived is not None  # a plan with no task returned above
        state, reason = derived
    if state == plan["state"] and (state == "abandoned" or plan["abandoned_by"] is None):
        return state
    # A plan abandoned because every task was abandoned holds no stamp: no record's abandonment took it down, so
    # no revision of another record returns it.
    update_head_conn(conn, "plans", plan, created_at, provenance, state=state,
                     abandon_reason=reason if state == "abandoned" else None, abandoned_by=None)
    write_plan_program_conn(conn, plan_id, created_at, provenance, returned=returned)
    return state


def write_plan_program_conn(conn: Any, plan_id: str, created_at: str, provenance: dict[str, Any], *,
                            returned: bool = False) -> str | None:
    """Write the state of the program whose current revision lists the plan, when one does, and answer it."""

    row = conn.execute(
        "SELECT p.id FROM programs p JOIN program_member m ON m.program_revision_id=p.current_revision_id "
        "WHERE m.plan_id=?",
        (plan_id,),
    ).fetchone()
    if row is None:
        return None
    from kaizen_components.program_state import write_program_state_conn

    return write_program_state_conn(conn, str(row[0]), created_at, provenance, returned=returned)


def reconcile_states() -> dict[str, dict[str, str]]:
    """Derive every plan's state, then every program's, in one write, and answer each record whose state changed as
    id to new state. Completed and abandoned records and records with no member stay as they are, so a second run
    changes nothing."""

    from kaizen_components.program_state import write_program_state_conn

    provenance = creator_provenance().as_dict()

    def operation(conn: Any, _attempt: int) -> dict[str, dict[str, str]]:
        created_at = now()
        before = {table: dict(conn.execute(f"SELECT id, state FROM {table}").fetchall())
                  for table in ("plans", "programs")}
        for plan_id in before["plans"]:
            write_plan_state_conn(conn, plan_id, created_at, provenance)
        for program_id in before["programs"]:
            write_program_state_conn(conn, program_id, created_at, provenance)
        after = {table: dict(conn.execute(f"SELECT id, state FROM {table}").fetchall())
                 for table in ("plans", "programs")}
        return {f"{table}_changed": {record_id: state for record_id, state in after[table].items()
                                     if before[table].get(record_id) != state}
                for table in ("plans", "programs")}

    return write_tx(operation)


__all__ = [
    "EVERY_TASK_ABANDONED", "derive_plan_state", "reconcile_states", "revised_plan_state",
    "write_plan_program_conn", "write_plan_state_conn",
]
