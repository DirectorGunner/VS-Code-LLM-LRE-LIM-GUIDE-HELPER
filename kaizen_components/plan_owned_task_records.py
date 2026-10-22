"""Plan-owned task creation, revision, state change, and inspection commands."""
from __future__ import annotations

from kaizen_components.language_text import word

from typing import Any
from kaizen_components.db import fetch_all
from kaizen_components.denials import KaizenDenied
from kaizen_components.planning_support import decode_page_cursor, encode_page_cursor, page_limit
from kaizen_components.plan_task_support import _TASK_FIELDS, _task_row
from kaizen_components.planning_digests import PROVENANCE, task_chain

_REVISION_COLUMNS = ("id", "task_id", "plan_id", "created_at", "revision_number", *_TASK_FIELDS, "content_hash",
                     "previous_hash", *PROVENANCE)


def _touch(conn: Any, table: str, record_id: str, created_at: str, provenance: dict[str, Any],
           assignments: str = "", values: tuple[Any, ...] = ()) -> None:
    """Record the moment and the writer on a head row, with any further assignments given."""

    conn.execute(
        f"UPDATE {table} SET updated_at=?,model_execution_id=?,machine_id_hash=?,creator_kind=?{assignments} "
        "WHERE id=?",
        (created_at, provenance["model_execution_id"], provenance["machine_id_hash"], provenance["creator_kind"],
         *values, record_id),
    )


def task_revisions_conn(conn: Any, task_id: str) -> list[dict[str, Any]]:
    """Every revision of a task in revision_number order with the stored values its digest covers."""

    return [dict(zip(_REVISION_COLUMNS, row, strict=True)) for row in conn.execute(
        f"SELECT {','.join(_REVISION_COLUMNS)} FROM task_revision WHERE task_id=? ORDER BY revision_number",
        (task_id,),
    ).fetchall()]


def task_digests_verified_conn(conn: Any, task: dict[str, Any], revisions: list[dict[str, Any]]) -> bool:
    """Whether every stored digest and link of the task's revisions recomputes, and the head holds its current
    revision's digest and text."""

    current = next((revision for revision in revisions if revision["id"] == task["current_revision_id"]), None)
    return (current is not None
            and all(revision[key] == link[key]
                    for revision, link in zip(revisions, task_chain(revisions), strict=True) for key in link)
            and task["content_hash"] == current["content_hash"]
            and all(task[key] == current[key] for key in _TASK_FIELDS))


def inspect_task(task_id: str) -> dict[str, Any]:
    def reader(conn: Any) -> dict[str, Any]:
        task = _task_row(conn, task_id)
        revisions = conn.execute(
            "SELECT id,revision_number,content_hash,previous_hash,created_at "
            "FROM task_revision WHERE task_id=? ORDER BY revision_number", (task_id,),
        ).fetchall()
        history, prior = [], None
        for row in revisions:
            item: dict[str, Any] = dict(zip(("id", "revision_number", "content_hash", "previous_hash", "created_at"), row,
                                            strict=True))
            item["linked"] = item["previous_hash"] == prior
            prior = item["content_hash"]
            history.append(item)
        blockers = [
            {"id": row[0], "category": row[1], "state": row[2], "title": row[3], "summary": row[4]}
            for row in conn.execute(
                "SELECT id,category,state,title,summary FROM blocker WHERE task_revision_id=? ORDER BY created_at,id",
                (task["current_revision_id"],),
            ).fetchall()
        ]
        verified = task_digests_verified_conn(conn, task, task_revisions_conn(conn, task_id))
        return {"status": "OK", "record": task, "revisions": history, "blockers": blockers,
                "content_hash_verified": verified, "links_ok": bool(history) and all(item["linked"] for item in history)}

    from kaizen_components.db import read_retry
    return read_retry(reader)


def list_tasks(plan_id: str, limit: int = 100, cursor: str | None = None, *, state: str | None = None) -> dict[str, Any]:
    """One page of the plan's tasks in their order, or of its tasks in one state. The cursor carries the plan's
    order_version, so a later page read after a move or a delete is refused rather than skipping or repeating tasks."""

    bounded = page_limit(limit)
    scope = f"tasks:{plan_id}" if state is None else f"tasks:{plan_id}:{state}"
    after = decode_page_cursor(cursor, scope=scope, value_count=3)
    parameters: tuple[Any, ...] = ()
    cursor_where = ""
    if after is not None:
        if type(after[0]) is not int or type(after[1]) is not int or not isinstance(after[2], str) or not after[2]:
            raise KaizenDenied(
                "DENIED_CURSOR_INVALID",
                {"scope": scope, "required_action": word('runtime.savmi.planning.list_cursor')},
                exit_code=2,
            )
        cursor_where = "AND (task_order > ? OR (task_order = ? AND id > ?)) "
        parameters = (after[1], after[1], after[2])
    if state is not None:
        cursor_where += "AND state = ? "
        parameters = (*parameters, state)
    # The version and the page come from one statement, so they describe the same order.
    rows = fetch_all(
        "SELECT (SELECT order_version FROM plans WHERE id=?),id,task_order,task_number,title,summary,action,target,"
        f"destination,state,current_revision_id,updated_at FROM tasks WHERE plan_id=? {cursor_where}"
        "ORDER BY task_order,id LIMIT ?",
        (plan_id, plan_id, *parameters, bounded + 1),
    )
    if after is not None:
        held = rows or fetch_all("SELECT order_version FROM plans WHERE id=?", (plan_id,))
        if (held[0][0] if held else None) != after[0]:
            raise KaizenDenied(
                "DENIED_CURSOR_STALE",
                {"scope": scope, "required_action": word('runtime.savmi.planning.list_cursor_stale')},
                exit_code=2,
            )
    has_more = len(rows) > bounded
    page = rows[:bounded]
    next_cursor = (
        encode_page_cursor(scope, [page[-1][0], page[-1][2], page[-1][1]])
        if has_more and page
        else None
    )
    return {"status": "OK", "records": [
        {"id": row[1], "task_number": row[3], "title": row[4], "summary": row[5], "action": row[6],
         "target": row[7], "destination": row[8], "state": row[9], "current_revision_id": row[10],
         "updated_at": row[11]}
        for row in page
    ], "count": len(page), "plan_id": plan_id, "has_more": has_more, "next_cursor": next_cursor}



__all__ = ['inspect_task', 'list_tasks', 'task_digests_verified_conn', 'task_revisions_conn']

