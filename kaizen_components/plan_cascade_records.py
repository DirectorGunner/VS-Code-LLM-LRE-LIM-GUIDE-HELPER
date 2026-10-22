"""Abandonment that cascades from a plan to its ready tasks and from a program to its ready members and theirs,
and the return of everything one abandonment stamped when the abandoned record is revised."""

from __future__ import annotations

from typing import Any

from .plan_task_support import _members, _plan_row


def update_head_conn(conn: Any, table: str, record: dict[str, Any], created_at: str, provenance: dict[str, Any], *,
                     state: str, abandon_reason: str | None = None, abandoned_by: str | None = None) -> None:
    """Move a goals, programs or plans head row to a state; the record's revision and content hash stay where they
    are."""

    conn.execute(
        f"UPDATE {table} SET updated_at=?,state=?,abandon_reason=?,abandoned_by=?,model_execution_id=?,"
        "machine_id_hash=?,creator_kind=? WHERE id=? AND current_revision_id=?",
        (created_at, state, abandon_reason, abandoned_by, provenance["model_execution_id"],
         provenance["machine_id_hash"], provenance["creator_kind"], record["id"], record["current_revision_id"]),
    )


def abandon_ready_tasks_conn(conn: Any, plan_id: str, members: list[dict[str, Any]], abandoned_by: str,
                             created_at: str, provenance: dict[str, Any]) -> list[str]:
    """Abandon each ready task among the members, stamped with the record whose abandonment takes it down.

    Returns the ids of the tasks abandoned, in manifest order."""

    states = dict(conn.execute("SELECT id, state FROM tasks WHERE plan_id=?", (plan_id,)).fetchall())
    ready = [member["task_id"] for member in members if states.get(member["task_id"]) == "ready"]
    for task_id in ready:
        conn.execute(
            "UPDATE tasks SET updated_at=?,state='abandoned',abandoned_by=?,model_execution_id=?,"
            "machine_id_hash=?,creator_kind=? WHERE id=?",
            (created_at, abandoned_by, provenance["model_execution_id"], provenance["machine_id_hash"],
             provenance["creator_kind"], task_id),
        )
    return ready


def abandon_ready_members_conn(conn: Any, program_id: str, program_members: list[dict[str, Any]],
                               created_at: str, provenance: dict[str, Any]) -> tuple[list[str], list[str]]:
    """Abandon each ready or progressing member plan of a program and its ready tasks, each stamped with the program.
    Implemented, completed, and already abandoned members stay as they are.

    Returns the ids of the members abandoned and the ids of their tasks abandoned."""

    member_ids: list[str] = []
    task_ids: list[str] = []
    for entry in program_members:
        plan = _plan_row(conn, entry["plan_id"])
        if plan["state"] not in ("ready", "progressing"):
            continue
        task_ids.extend(abandon_ready_tasks_conn(
            conn, plan["id"], _members(conn, plan["current_revision_id"]), program_id, created_at, provenance,
        ))
        update_head_conn(conn, "plans", plan, created_at, provenance, state="abandoned", abandoned_by=program_id)
        member_ids.append(plan["id"])
    return member_ids, task_ids


def return_stamped_conn(conn: Any, record_id: str, created_at: str,
                        provenance: dict[str, Any]) -> tuple[list[str], list[str]]:
    """Return every task and plan stamped with the record's id to ready and clear the stamp.

    Returns the ids of the tasks and of the plans returned."""

    task_ids = [str(row[0]) for row in conn.execute(
        "SELECT id FROM tasks WHERE abandoned_by=? ORDER BY plan_id,task_order,id", (record_id,))]
    plan_ids = [str(row[0]) for row in conn.execute(
        "SELECT id FROM plans WHERE abandoned_by=? ORDER BY created_at,id", (record_id,))]
    for table in ("tasks", "plans"):
        conn.execute(
            f"UPDATE {table} SET updated_at=?,state='ready',abandon_reason=NULL,abandoned_by=NULL,"
            "model_execution_id=?,machine_id_hash=?,creator_kind=? WHERE abandoned_by=?",
            (created_at, provenance["model_execution_id"], provenance["machine_id_hash"],
             provenance["creator_kind"], record_id),
        )
    return task_ids, plan_ids


__all__ = [
    "abandon_ready_members_conn", "abandon_ready_tasks_conn", "return_stamped_conn", "update_head_conn",
]
