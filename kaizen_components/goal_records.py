"""Goal records: a goal is the durable statement of intent whose record lists the plans, programs and research
records its work consists of, with revisions and a state held on its head row. Nothing below a goal knows the goal."""
from __future__ import annotations

from kaizen_components.json_text import json_text
from kaizen_components.language_text import command, word

import json
from typing import Any
from kaizen_components.db import fetch_all, read_retry
from kaizen_components.denials import KaizenDenied
from kaizen_components.hashing import utc_text_hash, validate_text_fields
from kaizen_components.planning_support import decode_page_cursor, encode_page_cursor, optional_text, page_limit, reject_unknown, required_text


_FIELDS = ("title", "summary", "goal_text", "scope_text", "assumptions", "acceptance_criteria")
_PROVENANCE = ("model_execution_id", "machine_id_hash", "creator_kind")
_COLUMNS = ("id", "created_at", "updated_at", *_FIELDS, "work_ids", "state", "current_revision_id", "content_hash",
            *_PROVENANCE, "abandon_reason", "abandoned_by")
_LIST_WORK = ('runtime.savmi.planning.goal_work_list')


def _definition(payload: dict[str, Any], current: dict[str, Any] | None = None) -> dict[str, str]:
    base = current or {}
    values = {
        "title": required_text(payload, "title") if "title" in payload else str(base.get("title", "")),
        "summary": required_text(payload, "summary") if "summary" in payload else str(base.get("summary", "")),
        "goal_text": required_text(payload, "goal_text") if "goal_text" in payload else str(base.get("goal_text", "")),
        "scope_text": optional_text(payload, "scope_text", str(base.get("scope_text", ""))),
        "assumptions": optional_text(payload, "assumptions", str(base.get("assumptions", ""))),
        "acceptance_criteria": optional_text(
            payload, "acceptance_criteria", str(base.get("acceptance_criteria", ""))
        ),
    }
    if not values["title"] or not values["summary"] or not values["goal_text"]:
        raise KaizenDenied(
            "DENIED_REQUIRED_FIELDS",
            {"fields": [name for name in ("title", "summary", "goal_text") if not values[name]],
             "required_action": word('runtime.savmi.planning.goal_required_text')},
            exit_code=2,
        )
    validate_text_fields({"title": values["title"], "summary": values["summary"]}, record_type="goal")
    return values


def _work_ids(payload: dict[str, Any], current: dict[str, Any] | None = None) -> list[str]:
    """The work list a payload names, in list order; on revise, the current list when omitted."""

    if "work_ids" not in payload:
        return list(current["work_ids"]) if current else []
    raw = payload["work_ids"]
    if not isinstance(raw, list) or not all(isinstance(item, str) and item.strip() for item in raw):
        raise KaizenDenied(
            "DENIED_FIELD_VALUE",
            {"field": "work_ids", "expected": word('runtime.core.answer.array_plan_program_research'),
             "required_action": word(_LIST_WORK, command_scope_plan_search=command('scope', 'plan', 'search'), command_scope_program_search=command('scope', 'program', 'search'))},
            exit_code=2,
        )
    ids = [item.strip() for item in raw]
    for index, record_id in enumerate(ids):
        if record_id in ids[:index]:
            raise KaizenDenied(
                "DENIED_DUPLICATE_REFERENCE",
                {"field": "work_ids", "id": record_id,
                 "required_action": word('runtime.savmi.planning.goal_work_duplicate')},
                exit_code=2,
            )
    return ids


def _work_table(record_id: str) -> str:
    return "programs" if record_id.startswith("prg_") else "plans"


def _validate_work(conn: Any, work_ids: list[str]) -> None:
    """Refuse a work list naming a record that does not exist."""

    for record_id in work_ids:
        table = _work_table(record_id)
        if conn.execute(f"SELECT 1 FROM {table} WHERE id=?", (record_id,)).fetchone() is None:
            raise KaizenDenied(
                "DENIED_RECORD_NOT_FOUND",
                {"id": record_id, "table": table, "field": "work_ids", "required_action": word(_LIST_WORK, command_scope_plan_search=command('scope', 'plan', 'search'), command_scope_program_search=command('scope', 'program', 'search'))},
                exit_code=1,
            )


def _work_states(conn: Any, work_ids: list[str]) -> dict[str, str]:
    """The current state of each listed record."""

    states: dict[str, str] = {}
    for table in ("plans", "programs"):
        ids = [record_id for record_id in work_ids if _work_table(record_id) == table]
        if ids:
            states.update(conn.execute(
                f"SELECT id, state FROM {table} WHERE id IN ({','.join('?' * len(ids))})", ids,
            ).fetchall())
    return states


def _work_text(work_ids: list[str]) -> str:
    return json_text(list(work_ids), separators=(",", ":"))


def _hash(goal_id: str, revision_id: str, revision_number: int, created_at: str, fields: dict[str, Any],
          work_ids: list[str], previous_hash: str | None, provenance: dict[str, Any]) -> str:
    """Digest of one goal revision from its text and its work list; the state is a fact the head row holds, so it
    is not content."""

    return utc_text_hash({
        "kind": "goal_revision", "goal_id": goal_id, "revision_id": revision_id,
        "revision_number": revision_number, "created_at": created_at,
        **{key: fields[key] for key in _FIELDS}, "work_ids": list(work_ids),
        "previous_hash": previous_hash, **{key: provenance[key] for key in _PROVENANCE},
    })


def _goal_row(conn: Any, goal_id: str) -> dict[str, Any]:
    row = conn.execute(f"SELECT {','.join(_COLUMNS)} FROM goals WHERE id=?", (goal_id,)).fetchone()
    if row is None:
        raise KaizenDenied(
            "DENIED_RECORD_NOT_FOUND",
            {"id": goal_id, "table": "goals", "required_action": word('runtime.savmi.planning.goal_missing', command_scope_goal_search=command('scope', 'goal', 'search'))},
            exit_code=1,
        )
    record: dict[str, Any] = dict(zip(_COLUMNS, row, strict=True))
    record["work_ids"] = json.loads(record["work_ids"])
    return record


def _insert_revision(conn: Any, *, goal_id: str, revision_id: str, revision_number: int, created_at: str,
                     fields: dict[str, Any], work_ids: list[str], previous_hash: str | None,
                     provenance: dict[str, Any]) -> str:
    content_hash = _hash(goal_id, revision_id, revision_number, created_at, fields, work_ids, previous_hash, provenance)
    values = (revision_id, goal_id, created_at, revision_number, *(fields[key] for key in _FIELDS),
              _work_text(work_ids), content_hash, previous_hash, *(provenance[key] for key in _PROVENANCE))
    conn.execute(
        f"INSERT INTO goal_revision (id,goal_id,created_at,revision_number,{','.join(_FIELDS)},work_ids,"
        f"content_hash,previous_hash,{','.join(_PROVENANCE)}) VALUES ({','.join('?' * len(values))})",
        values,
    )
    return content_hash


def return_listing_goals_conn(conn: Any, record_ids: list[str], created_at: str,
                              provenance: dict[str, Any]) -> list[str]:
    """A revision of a listed record, or of work under it, returns every implemented or completed goal listing the
    record to ready; an abandoned goal stays. Returns the ids of the goals returned, in creation order."""

    returned: list[str] = []
    for record_id in record_ids:
        rows = conn.execute(
            "SELECT id FROM goals WHERE state IN ('implemented','completed') AND instr(work_ids, ?) > 0 "
            "ORDER BY created_at, id", (f'"{record_id}"',),
        ).fetchall()
        for (goal_id,) in rows:
            conn.execute(
                "UPDATE goals SET updated_at=?,state='ready',model_execution_id=?,machine_id_hash=?,creator_kind=? "
                "WHERE id=?",
                (created_at, *(provenance[key] for key in _PROVENANCE), goal_id),
            )
            returned.append(str(goal_id))
    return returned


def inspect_goal(goal_id: str) -> dict[str, Any]:
    def reader(conn: Any) -> dict[str, Any]:
        current = _goal_row(conn, goal_id)
        columns = ("id", "revision_number", "created_at", *_FIELDS, "work_ids", "content_hash", "previous_hash",
                   *_PROVENANCE)
        history, prior, verified = [], None, False
        for row in conn.execute(
            f"SELECT {','.join(columns)} FROM goal_revision WHERE goal_id=? ORDER BY revision_number", (goal_id,),
        ).fetchall():
            revision: dict[str, Any] = dict(zip(columns, row, strict=True))
            revision["work_ids"] = json.loads(revision["work_ids"])
            digest = _hash(goal_id, revision["id"], int(revision["revision_number"]), revision["created_at"],
                           revision, revision["work_ids"], revision["previous_hash"], revision)
            if revision["id"] == current["current_revision_id"]:
                verified = digest == current["content_hash"]
            item = {key: revision[key] for key in ("id", "revision_number", "created_at", "work_ids",
                                                    "content_hash", "previous_hash")}
            item["linked"] = item["previous_hash"] == prior
            prior = item["content_hash"]
            history.append(item)
        return {"status": "OK", "record": current, "revisions": history, "content_hash_verified": verified,
                "links_ok": bool(history) and all(item["linked"] for item in history)}

    return read_retry(reader)


def list_goals(limit: int = 100, cursor: str | None = None) -> dict[str, Any]:
    bounded = page_limit(limit)
    after = decode_page_cursor(cursor, scope="goals", value_count=2)
    if after is None:
        where, parameters = "", ()
    elif all(isinstance(value, str) and value for value in after):
        where = "WHERE (updated_at < ? OR (updated_at = ? AND id < ?))"
        parameters = (after[0], after[0], after[1])
    else:
        raise KaizenDenied(
            "DENIED_CURSOR_INVALID",
            {"scope": "goals", "required_action": word('runtime.savmi.planning.list_cursor')},
            exit_code=2,
        )
    rows = fetch_all(
        "SELECT id,title,summary,state,current_revision_id,updated_at FROM goals "
        f"{where} ORDER BY updated_at DESC,id DESC LIMIT ?",
        (*parameters, bounded + 1),
    )
    has_more = len(rows) > bounded
    page = rows[:bounded]
    next_cursor = (
        encode_page_cursor("goals", [page[-1][5], page[-1][0]])
        if has_more and page
        else None
    )
    return {
        "status": "OK",
        "records": [
            {"id": row[0], "title": row[1], "summary": row[2], "state": row[3],
             "current_revision_id": row[4], "updated_at": row[5]}
            for row in page
        ],
        "count": len(page),
        "has_more": has_more,
        "next_cursor": next_cursor,
    }


def _like_escape(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def search_goals(payload: dict[str, Any], limit: int = 100) -> dict[str, Any]:
    """Bounded lexical search over goal title, summary, and goal text."""

    reject_unknown(payload, ("query", "cursor"))
    query = required_text(payload, "query")
    bounded = page_limit(limit)
    after = decode_page_cursor(payload.get("cursor"), scope="goals-search", value_count=2)
    pattern = f"%{_like_escape(query)}%"
    where = (
        "WHERE (title LIKE ? ESCAPE '\\' OR summary LIKE ? ESCAPE '\\' "
        "OR goal_text LIKE ? ESCAPE '\\')"
    )
    parameters: tuple[Any, ...] = (pattern, pattern, pattern)
    if after is not None:
        if not all(isinstance(value, str) and value for value in after):
            raise KaizenDenied(
                "DENIED_CURSOR_INVALID",
                {"scope": "goals-search",
                 "required_action": word('runtime.savmi.planning.search_cursor')},
                exit_code=2,
            )
        where += " AND (updated_at < ? OR (updated_at = ? AND id < ?))"
        parameters = (*parameters, after[0], after[0], after[1])
    rows = fetch_all(
        "SELECT id,title,summary,state,current_revision_id,updated_at FROM goals "
        f"{where} ORDER BY updated_at DESC,id DESC LIMIT ?",
        (*parameters, bounded + 1),
    )
    has_more = len(rows) > bounded
    page = rows[:bounded]
    next_cursor = (
        encode_page_cursor("goals-search", [page[-1][5], page[-1][0]]) if has_more and page else None
    )
    return {
        "status": "OK",
        "query": query,
        "records": [
            {"id": row[0], "title": row[1], "summary": row[2], "state": row[3],
             "current_revision_id": row[4], "updated_at": row[5]}
            for row in page
        ],
        "count": len(page),
        "has_more": has_more,
        "next_cursor": next_cursor,
    }



__all__ = ['inspect_goal', 'list_goals', 'return_listing_goals_conn', 'search_goals']

