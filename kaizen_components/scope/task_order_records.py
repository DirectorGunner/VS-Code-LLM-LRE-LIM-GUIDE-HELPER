"""Move tasks of one plan or delete one of them in the tasks table: the plan's task set is that table, read by plan_id
and task_order, so neither writes a plan revision. A task keeps its number for life, and only its place moves."""

from __future__ import annotations

from kaizen_components.language_text import command, word

from typing import Any

from kaizen_components.db import now, write_tx
from kaizen_components.denials import KaizenDenied
from kaizen_components.planning_support import (
    creator_provenance,
    reject_unknown,
    required_id,
)
from kaizen_components.plan_task_support import _members, _plan_row, _raise_order_version, _task_row
from kaizen_components.program_records import return_above_conn
from kaizen_components.plan_state import write_plan_state_conn


_NAME_MOVED_TASKS = ('runtime.scope.planning.task_move_ids')
# The tables whose rows name a task revision: a task one of them names keeps its rows.
_REVISION_REFERENCES = (
    ("blocker", "task_revision_id"),
    ("blocker_evaluation", "task_revision_id"),
    ("session_task", "task_revision_id"),
)
_REVISION_DELETE_GUARD = "trg_task_revision_no_delete"


def _task_ids(payload: dict[str, Any]) -> list[str]:
    """The tasks to move, each named once."""

    raw = payload.get("task_ids")
    if (not isinstance(raw, list) or not raw or not all(isinstance(item, str) and item.strip() for item in raw)
            or len({item.strip() for item in raw}) != len(raw)):
        raise KaizenDenied(
            "DENIED_FIELD_VALUE",
            {"field": "task_ids", "expected": word('runtime.scope.answer.array_task_ids'), "required_action": word(_NAME_MOVED_TASKS, command_scope_plan_return=command('scope', 'plan', 'return'))},
            exit_code=2,
        )
    return [item.strip() for item in raw]


def _anchor_denial() -> KaizenDenied:
    return KaizenDenied(
        "DENIED_FIELD_VALUE",
        {"field": "after_task_id", "required_action": word('runtime.scope.planning.task_move_anchor')},
        exit_code=2,
    )


def _anchor(payload: dict[str, Any]) -> str | None:
    """The task the moved tasks go after, or None to move them first."""

    raw = payload.get("after_task_id")
    if raw is None:
        return None
    if not isinstance(raw, str) or not raw.strip():
        raise _anchor_denial()
    return raw.strip()


def _settle_plan(conn: Any, plan: dict[str, Any], created_at: str, provenance: dict[str, Any]) -> str:
    """Stamp the plan head as touched and answer the state its tasks now give; the program above follows."""

    conn.execute("UPDATE plans SET updated_at=? WHERE id=?", (created_at, plan["id"]))
    plan_state = write_plan_state_conn(conn, plan["id"], created_at, provenance)
    return_above_conn(conn, plan["id"], created_at, provenance)
    return plan_state


def _renumber(conn: Any, plan_id: str, moved: list[tuple[str, int]], created_at: str) -> None:
    """tasks holds each position under a unique (plan_id, task_order) index, so a moved task first steps past
    every position in use and then takes its new one."""

    highest = int(conn.execute(
        "SELECT COALESCE(MAX(task_order),0) FROM tasks WHERE plan_id=?", (plan_id,)
    ).fetchone()[0])
    for step, (task_id, _order) in enumerate(moved, start=1):
        conn.execute("UPDATE tasks SET task_order=? WHERE id=?", (highest + step, task_id))
    for task_id, order in moved:
        conn.execute("UPDATE tasks SET task_order=?,updated_at=? WHERE id=?", (order, created_at, task_id))


def _require_current(plan: dict[str, Any], expected: str, field: str, abandoned_phrase: str) -> None:
    """Refuse a submission naming another revision than the plan's current one, and an abandoned plan."""

    if plan["current_revision_id"] != expected:
        stale = {field: expected, field.replace("expected", "current"): plan["current_revision_id"]}
        if field == "expected_revision_id":
            stale["current_hash"] = plan["content_hash"]
        raise KaizenDenied(
            "DENIED_STALE_REVISION" if field == "expected_revision_id" else "DENIED_STALE_PLAN_REVISION",
            {**stale, "required_action": word('runtime.scope.planning.plan_stale', command_scope_plan_return=command('scope', 'plan', 'return'))},
            exit_code=2,
        )
    if plan["state"] == "abandoned":
        raise KaizenDenied(
            "DENIED_RECORD_ABANDONED",
            {"id": plan["id"], "abandon_reason": plan["abandon_reason"], "abandoned_by": plan["abandoned_by"],
             "required_action": word(abandoned_phrase)},
            exit_code=2,
        )


def reorder_tasks(plan_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Move the named ready tasks, as one block in the order named, after the named task or first.

    Every other task keeps its order relative to the rest, and every task keeps its number and its task revision. The
    move applies to the order as it stands inside this write, so two sessions' moves both survive. Completed and
    abandoned tasks never move, since the situation report reads their order as the order they ran in. A move that
    changes no place changes nothing.
    """

    reject_unknown(payload, ("expected_revision_id", "task_ids", "after_task_id"))
    expected = required_id(payload, "expected_revision_id")
    task_ids = _task_ids(payload)
    anchor = _anchor(payload)
    created_at, provenance = now(), creator_provenance().as_dict()

    def operation(conn: Any, _attempt: int) -> dict[str, Any]:
        plan = _plan_row(conn, plan_id)
        _require_current(plan, expected, "expected_revision_id", 'runtime.scope.planning.task_reorder_parent_abandoned')
        members = _members(conn, expected)
        held = {member["task_id"]: place for place, member in enumerate(members, start=1)}
        unknown = [task_id for task_id in task_ids if task_id not in held]
        if unknown:
            raise KaizenDenied(
                "DENIED_TASK_NOT_IN_CURRENT_PLAN",
                {"task_ids": unknown, "plan_id": plan_id, "plan_revision_id": expected,
                 "required_action": word(_NAME_MOVED_TASKS, command_scope_plan_return=command('scope', 'plan', 'return'))},
                exit_code=2,
            )
        if anchor is not None and (anchor not in held or anchor in task_ids):
            raise _anchor_denial()
        settled = [task_id for task_id in task_ids if _task_row(conn, task_id)["state"] != "ready"]
        if settled:
            raise KaizenDenied(
                "DENIED_TASK_SETTLED",
                {"task_ids": settled, "required_action": word('runtime.scope.planning.task_move_settled')},
                exit_code=2,
            )
        named = set(task_ids)
        rest = [member["task_id"] for member in members if member["task_id"] not in named]
        at = 0 if anchor is None else rest.index(anchor) + 1
        ordered = [*rest[:at], *task_ids, *rest[at:]]
        moved = [(task_id, place) for place, task_id in enumerate(ordered, start=1) if held[task_id] != place]
        numbers = {member["task_id"]: member["task_number"] for member in members}
        answer = {"status": "OK", "id": plan_id, "revision_id": expected, "plan_revision_id": expected,
                  "content_hash": plan["content_hash"], "after_task_id": anchor,
                  "tasks": [{"task_id": task_id, "task_number": numbers[task_id]} for task_id in task_ids]}
        if not moved:
            return {**answer, "unchanged": True}
        _renumber(conn, plan_id, moved, created_at)
        _raise_order_version(conn, plan_id)
        return {**answer, "plan_state": _settle_plan(conn, plan, created_at, provenance),
                "moved_task_count": len(moved)}

    return write_tx(operation)


def _references(conn: Any, task_id: str) -> list[dict[str, Any]]:
    """The rows of other tables naming one of the task's revisions, by table."""

    found = []
    for table, column in _REVISION_REFERENCES:
        ids = [str(row[0]) for row in conn.execute(
            f"SELECT rowid FROM {table} WHERE {column} IN (SELECT id FROM task_revision WHERE task_id=?) ORDER BY rowid",
            (task_id,),
        ).fetchall()]
        if ids:
            found.append({"table": table, "column": column, "count": len(ids)})
    return found


def _delete_rows(conn: Any, task_id: str) -> int:
    """Remove the task's revisions and its row, with the revision delete guard lifted only meanwhile."""

    guard = conn.execute("SELECT sql FROM sqlite_master WHERE type='trigger' AND name=?",
                         (_REVISION_DELETE_GUARD,)).fetchone()
    if guard is None:
        raise KaizenDenied(
            "DENIED_REHASH_GUARD_MISSING",
            {"table": "task_revision", "trigger": _REVISION_DELETE_GUARD,
             "required_action": word('runtime.scope.records.rehash_restore_trigger', command_manage_database_reconcile=command('manage', 'database', 'reconcile'))},
            exit_code=1,
        )
    conn.execute(f"DROP TRIGGER {_REVISION_DELETE_GUARD}")
    deleted = conn.execute("DELETE FROM task_revision WHERE task_id=?", (task_id,)).rowcount
    conn.execute("DELETE FROM tasks WHERE id=?", (task_id,))
    conn.execute(str(guard[0]))
    restored = conn.execute("SELECT sql FROM sqlite_master WHERE type='trigger' AND name=?",
                            (_REVISION_DELETE_GUARD,)).fetchone()
    if restored is None or restored[0] != guard[0]:
        raise KaizenDenied(
            "DENIED_REHASH_GUARD_CHANGED",
            {"table": "task_revision", "trigger": _REVISION_DELETE_GUARD,
             "required_action": word('runtime.scope.records.rehash_rollback')},
            exit_code=1,
        )
    return int(deleted)


def delete_task(task_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Remove a ready task with its revisions from the tasks table and move each later task up one place, every task
    keeping its number.

    Delete is for a task that is neither completed nor abandoned; one with work is refused toward `adapt task
    abandon`, and one a blocker, a blocker evaluation or a session attachment names keeps its rows.
    """

    reject_unknown(payload, ("expected_plan_revision_id",))
    expected = required_id(payload, "expected_plan_revision_id")
    created_at, provenance = now(), creator_provenance().as_dict()

    def operation(conn: Any, _attempt: int) -> dict[str, Any]:
        task = _task_row(conn, task_id)
        plan_id = task["plan_id"]
        plan = _plan_row(conn, plan_id)
        _require_current(plan, expected, "expected_plan_revision_id",
                         'runtime.scope.planning.task_delete_parent_abandoned')
        if task["state"] != "ready":
            raise KaizenDenied(
                "DENIED_TASK_HAS_WORK",
                {"task_id": task_id, "state": task["state"],
                 "required_action": word('runtime.scope.planning.task_delete_has_work', command_adapt_task_abandon=command('adapt', 'task', 'abandon'))},
                exit_code=2,
            )
        members = _members(conn, expected)
        if len(members) == 1:
            # A plan has at least one task, so its only task is revised or abandoned, never deleted.
            raise KaizenDenied(
                "DENIED_TASK_LAST",
                {"task_id": task_id, "plan_id": plan_id,
                 "required_action": word('runtime.scope.planning.task_delete_last',
                                         command_scope_task_revise=command('scope', 'task', 'revise'),
                                         command_adapt_task_abandon=command('adapt', 'task', 'abandon'))},
                exit_code=2,
            )
        references = _references(conn, task_id)
        if references:
            raise KaizenDenied(
                "DENIED_TASK_REFERENCED",
                {"task_id": task_id, "plan_id": plan_id, "references": references,
                 "required_action": word('runtime.scope.planning.task_delete_referenced', command_adapt_task_abandon=command('adapt', 'task', 'abandon'))},
                exit_code=2,
            )
        held = {member["task_id"]: place for place, member in enumerate(members, start=1)}
        kept = [member["task_id"] for member in members if member["task_id"] != task_id]
        moved = [(moved_id, place) for place, moved_id in enumerate(kept, start=1) if held[moved_id] != place]
        deleted = _delete_rows(conn, task_id)
        _renumber(conn, plan_id, moved, created_at)
        _raise_order_version(conn, plan_id)
        return {
            "status": "OK", "id": task_id, "task_number": task["task_number"],
            "revision_id": task["current_revision_id"], "plan_id": plan_id,
            "plan_revision_id": expected, "content_hash": plan["content_hash"],
            "plan_state": _settle_plan(conn, plan, created_at, provenance),
            "moved_task_count": len(moved), "deleted_task_revision_count": deleted,
        }

    return write_tx(operation)


__all__ = ["delete_task", "reorder_tasks"]
