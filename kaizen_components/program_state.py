"""The state of a program, derived from the states of the plan and research records its current revision lists.

A plan changing state changes its program's state in the same write. Ready means every member is ready. Implemented
means no member is ready or progressing and at least one is implemented or completed. Abandoned means every member
is abandoned. Any other mix is progressing. Completed is written only by `adapt program complete`, and abandoned
also by `adapt program abandon`, so the derivation leaves those two alone, except that work under a completed
program returns it. A revision of the program returns it to progressing when a member has left ready, and to ready
otherwise.
"""
from __future__ import annotations

from typing import Any

from kaizen_components.plan_cascade_records import update_head_conn
from kaizen_components.program_support import _program_row


def derive_program_state(member_states: list[str]) -> str | None:
    """The state the members give; None for a program with no member."""

    if not member_states:
        return None
    if all(state == "abandoned" for state in member_states):
        return "abandoned"
    if not any(state in ("ready", "progressing") for state in member_states):
        return "implemented"
    if all(state == "ready" for state in member_states):
        return "ready"
    return "progressing"


def revised_program_state(member_states: list[str]) -> str:
    """The state a revision returns the program to: progressing when a member has left ready, else ready."""

    return "progressing" if any(state != "ready" for state in member_states) else "ready"


def write_program_state_conn(conn: Any, program_id: str, created_at: str, provenance: dict[str, Any], *,
                             returned: bool = False, revised: bool = False) -> str:
    """Write the program's state from its current members in the caller's write and answer it.

    revised marks a revision of the program, which writes the revised state and clears the abandonment. returned
    marks work returned under a member: a completed program takes the derived state. An abandoned program stays
    abandoned, and a program with no member is left as it is."""

    program = _program_row(conn, program_id)
    member_states = [str(row[0]) for row in conn.execute(
        "SELECT p.state FROM program_member m JOIN plans p ON p.id=m.plan_id WHERE m.program_revision_id=? "
        "ORDER BY m.execution_order",
        (program["current_revision_id"],),
    ).fetchall()]
    if not member_states:
        return program["state"]
    if revised:
        state = revised_program_state(member_states)
    elif program["state"] == "abandoned" or (program["state"] == "completed" and not returned):
        return program["state"]
    else:
        state = derive_program_state(member_states)
        assert state is not None  # a program with no member returned above
    if state == program["state"] and (state == "abandoned" or program["abandoned_by"] is None):
        return state
    update_head_conn(conn, "programs", program, created_at, provenance, state=state)
    return state


__all__ = ["derive_program_state", "revised_program_state", "write_program_state_conn"]
