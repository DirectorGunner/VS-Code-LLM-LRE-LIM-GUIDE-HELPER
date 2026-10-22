"""Scope goal authoring."""
from __future__ import annotations

from kaizen_components.language_text import command, word

from typing import Any
from kaizen_components.db import new_id, now, write_tx
from kaizen_components.denials import KaizenDenied
from kaizen_components.planning_support import creator_provenance, reject_unknown, required_id, validate_goal_admission
from kaizen_components.goal_records import _FIELDS
from kaizen_components.goal_records import _PROVENANCE
from kaizen_components.goal_records import _definition
from kaizen_components.goal_records import _goal_row
from kaizen_components.goal_records import _insert_revision
from kaizen_components.goal_records import _validate_work
from kaizen_components.goal_records import _work_ids
from kaizen_components.goal_records import _work_text


def create_goal(payload: dict[str, Any]) -> dict[str, Any]:
    reject_unknown(payload, (*_FIELDS, "work_ids"))
    fields = _definition(payload)
    work_ids = _work_ids(payload)
    goal_id, revision_id, created_at = new_id("g"), new_id("gr"), now()
    provenance = creator_provenance().as_dict()

    def operation(conn: Any, _attempt: int) -> dict[str, Any]:
        _validate_work(conn, work_ids)
        advisories = validate_goal_admission(fields)
        content_hash = _insert_revision(
            conn, goal_id=goal_id, revision_id=revision_id, revision_number=1, created_at=created_at,
            fields=fields, work_ids=work_ids, previous_hash=None, provenance=provenance,
        )
        values = (goal_id, created_at, created_at, *(fields[key] for key in _FIELDS), _work_text(work_ids),
                  revision_id, content_hash, *(provenance[key] for key in _PROVENANCE))
        conn.execute(
            f"INSERT INTO goals (id,created_at,updated_at,{','.join(_FIELDS)},work_ids,state,current_revision_id,"
            f"content_hash,{','.join(_PROVENANCE)}) "
            f"VALUES ({','.join('?' * 10)},'ready',{','.join('?' * 5)})",
            values,
        )
        result = {"status": "OK", "id": goal_id, "revision_id": revision_id, "content_hash": content_hash,
                  "state": "ready", "work_count": len(work_ids)}
        if advisories:
            result["advisories"] = advisories
        return result

    return write_tx(operation)


def revise_goal(goal_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    allowed = {*_FIELDS, "work_ids", "expected_revision_id"}
    reject_unknown(payload, allowed)
    expected = required_id(payload, "expected_revision_id")
    revision_id, created_at = new_id("gr"), now()
    provenance = creator_provenance().as_dict()

    def operation(conn: Any, _attempt: int) -> dict[str, Any]:
        current = _goal_row(conn, goal_id)
        if current["current_revision_id"] != expected:
            raise KaizenDenied(
                "DENIED_STALE_REVISION",
                {"expected_revision_id": expected, "current_revision_id": current["current_revision_id"],
                 "current_hash": current["content_hash"],
                 "required_action": word('runtime.savmi.planning.goal_stale', command_scope_goal_return=command('scope', 'goal', 'return'))},
                exit_code=2,
            )
        return _revise_goal(conn, current, payload, revision_id, created_at, provenance)

    return write_tx(operation)


def _revise_goal(conn: Any, current: dict[str, Any], payload: dict[str, Any], revision_id: str, created_at: str,
                 provenance: dict[str, Any]) -> dict[str, Any]:
    """Write the goal's next revision. A revision returns the goal to ready; a goal's abandonment abandons nothing,
    so its revision returns only the goal."""

    goal_id = current["id"]
    fields = _definition(payload, current)
    work_ids = _work_ids(payload, current)
    _validate_work(conn, work_ids)
    advisories = validate_goal_admission(fields)
    number = int(conn.execute(
        "SELECT COALESCE(MAX(revision_number),0)+1 FROM goal_revision WHERE goal_id=?", (goal_id,)
    ).fetchone()[0])
    content_hash = _insert_revision(
        conn, goal_id=goal_id, revision_id=revision_id, revision_number=number, created_at=created_at,
        fields=fields, work_ids=work_ids, previous_hash=current["content_hash"], provenance=provenance,
    )
    conn.execute(
        f"UPDATE goals SET updated_at=?,{','.join(f'{key}=?' for key in _FIELDS)},work_ids=?,state='ready',"
        "abandon_reason=NULL,abandoned_by=NULL,current_revision_id=?,content_hash=?,model_execution_id=?,"
        "machine_id_hash=?,creator_kind=? WHERE id=? AND current_revision_id=?",
        (created_at, *(fields[key] for key in _FIELDS), _work_text(work_ids), revision_id, content_hash,
         *(provenance[key] for key in _PROVENANCE), goal_id, current["current_revision_id"]),
    )
    result = {"status": "OK", "id": goal_id, "revision_id": revision_id, "revision_number": number,
              "content_hash": content_hash, "state": "ready", "work_count": len(work_ids)}
    if advisories:
        result["advisories"] = advisories
    return result

__all__ = ['create_goal', 'revise_goal']

