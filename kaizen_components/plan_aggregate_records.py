"""Durable plan aggregate commands and reads."""
from __future__ import annotations

from kaizen_components.language_text import word

from typing import Any
from kaizen_components.db import fetch_all, read_retry
from kaizen_components.denials import KaizenDenied
from kaizen_components.planning_support import decode_page_cursor, encode_page_cursor, page_limit
from kaizen_components.plan_doctrine_ids import shown_ids
from kaizen_components.plan_revision_archive import hash_fields
from kaizen_components.plan_task_support import _PLAN_FIELDS, _members, _plan_row, _task_hash
from kaizen_components.planning_digests import PROVENANCE, plan_chain


COMPLETION_QUESTION_PREFIX = "Is this plan complete?"
_REVISION_COLUMNS = ("id", "plan_id", "created_at", "revision_number", *_PLAN_FIELDS,
                     "content_hash", "previous_hash", *PROVENANCE, "owner_explicit")
_TASK_COLUMNS = ("id", "current_revision_id", "content_hash", "revision_number", "created_at", "title", "summary",
                 "body", "action", "target", "destination", "previous_hash", *PROVENANCE)


def plan_revisions_conn(conn: Any, plan_id: str) -> list[dict[str, Any]]:
    """Every revision of a plan or research record in revision_number order with the stored values its digest
    covers: its digest fields as `fields`, archived columns restored."""

    revisions: list[dict[str, Any]] = [dict(zip(_REVISION_COLUMNS, row, strict=True)) for row in conn.execute(
        f"SELECT {','.join(_REVISION_COLUMNS)} FROM plan_revision WHERE plan_id=? ORDER BY revision_number",
        (plan_id,),
    ).fetchall()]
    for revision in revisions:
        revision["fields"] = hash_fields(conn, revision["id"], {key: revision[key] for key in _PLAN_FIELDS})
    return revisions


def _tasks_verified_conn(conn: Any, plan_id: str) -> bool:
    """Whether every task of the plan holds its current revision's digest, recomputed from that revision's row."""

    rows = conn.execute(
        "SELECT t.id,t.current_revision_id,t.content_hash,r.revision_number,r.created_at,r.title,r.summary,r.body,"
        "r.action,r.target,r.destination,r.previous_hash,r.model_execution_id,r.machine_id_hash,r.creator_kind "
        "FROM tasks t LEFT JOIN task_revision r ON r.id=t.current_revision_id AND r.task_id=t.id "
        "WHERE t.plan_id=? ORDER BY t.task_order", (plan_id,),
    ).fetchall()
    for row in rows:
        task = dict(zip(_TASK_COLUMNS, row, strict=True))
        if task["revision_number"] is None:
            return False
        fields = {key: task[key] for key in ("title", "summary", "body", "action", "target", "destination")}
        digest = _task_hash(task["id"], task["current_revision_id"], plan_id, int(task["revision_number"]),
                            task["created_at"], fields, task["previous_hash"],
                            {key: task[key] for key in PROVENANCE})
        if digest != task["content_hash"]:
            return False
    return True


def plan_digests_verified_conn(conn: Any, plan: dict[str, Any], revisions: list[dict[str, Any]]) -> bool:
    """Whether every stored digest and link of the record's revisions recomputes, every task holds its current
    revision's digest, and the head holds its current revision's digest and text."""

    current = next((revision for revision in revisions if revision["id"] == plan["current_revision_id"]), None)
    return (current is not None
            and all(revision[key] == link[key]
                    for revision, link in zip(revisions, plan_chain(revisions), strict=True) for key in link)
            and _tasks_verified_conn(conn, plan["id"])
            and plan["content_hash"] == current["content_hash"]
            and all(plan[key] == current[key] for key in _PLAN_FIELDS))


def inspect_plan(plan_id: str, plan_type: str | None = None, *, permids: bool = False) -> dict[str, Any]:
    """The record with its revisions. Its doctrine_ids are the stored display ids, or with permids the stored
    permanent ids."""

    def reader(conn: Any) -> dict[str, Any]:
        current = _plan_row(conn, plan_id, plan_type)
        current["tasks"] = _members(conn, current["current_revision_id"])
        if current["design_spec_json"] is not None:
            from kaizen_components.design_specs import read_spec

            current["design_spec"] = read_spec(conn, current["design_spec_json"], include_core=False, strict=False)
        revisions = conn.execute(
            "SELECT id,revision_number,created_at,content_hash,previous_hash,"
            "plan_type,plan_group_id FROM plan_revision WHERE plan_id=? ORDER BY revision_number",
            (plan_id,),
        ).fetchall()
        history, prior = [], None
        for row in revisions:
            item: dict[str, Any] = dict(zip(
                ("id", "revision_number", "created_at", "content_hash", "previous_hash",
                 "plan_type", "plan_group_id"),
                row, strict=True,
            ))
            item["linked"] = item["previous_hash"] == prior
            prior = item["content_hash"]
            history.append(item)
        verified = plan_digests_verified_conn(conn, current, plan_revisions_conn(conn, plan_id))
        current["doctrine_ids"] = shown_ids(current["doctrine_ids"], permids=permids)
        return {"status": "OK", "record": current, "revisions": history,
                "content_hash_verified": verified, "links_ok": bool(history) and all(item["linked"] for item in history)}

    return read_retry(reader)


def list_plans(limit: int = 100, cursor: str | None = None, plan_type: str | None = None) -> dict[str, Any]:
    """List plan and research records in group, update and id order; with plan_type, only that type."""

    bounded = page_limit(limit)
    after = decode_page_cursor(cursor, scope="plans", value_count=3)
    clauses: list[str] = []
    parameters: list[Any] = []
    if plan_type is not None:
        clauses.append("plan_type=?")
        parameters.append(plan_type)
    if after is not None:
        valid = (
            isinstance(after[0], str)
            and isinstance(after[1], str)
            and bool(after[1])
            and isinstance(after[2], str)
            and bool(after[2])
        )
        if not valid:
            raise KaizenDenied(
                "DENIED_CURSOR_INVALID",
                {"scope": "plans", "required_action": word('runtime.savmi.planning.list_cursor')},
                exit_code=2,
            )
        clauses.append("(COALESCE(plan_group_id,''),updated_at,id) > (?,?,?)")
        parameters.extend(after)
    where = f"WHERE {' AND '.join(clauses)} " if clauses else ""
    rows = fetch_all(
        "SELECT id,plan_type,plan_group_id,state,title,summary,"
        "current_revision_id,updated_at FROM plans "
        f"{where}"
        "ORDER BY COALESCE(plan_group_id,''),updated_at,id LIMIT ?",
        (*parameters, bounded + 1),
    )
    has_more = len(rows) > bounded
    page = rows[:bounded]
    next_cursor = (
        encode_page_cursor(
            "plans",
            [page[-1][2] or "", page[-1][7], page[-1][0]],
        )
        if has_more and page
        else None
    )
    return {"status": "OK", "records": [
        {"id": row[0], "plan_type": row[1], "plan_group_id": row[2], "state": row[3],
         "title": row[4], "summary": row[5],
         "current_revision_id": row[6], "updated_at": row[7]}
        for row in page
    ], "count": len(page), "has_more": has_more, "next_cursor": next_cursor}



__all__ = ['COMPLETION_QUESTION_PREFIX', 'inspect_plan', 'list_plans', 'plan_digests_verified_conn',
           'plan_revisions_conn']

