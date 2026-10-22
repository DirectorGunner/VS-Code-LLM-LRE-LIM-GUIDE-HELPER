"""Normalized blocker conditions and their append-only transitions."""

from __future__ import annotations

from kaizen_components.language_text import flag, word

from typing import Any

from kaizen_components.blocker_support import (
    AUTOMATIC_BLOCKER_BASES, NON_BLOCKER_CLASSIFICATIONS,
    _EVENT_COLUMNS, _MUTATION_FIELDS, _category, _deny, _event_hash,
    _event_number_and_hash, _expected_head, _head_hash, _head_row, _insert_event,
    _state, _task_revision, _validate_active_task, classify_automatic_blocker,
)
from kaizen_components.db import new_id, now, read_retry, write_tx
from kaizen_components.hashing import utc_text_hash, validate_text_fields
from kaizen_components.planning_support import (
    creator_provenance,
    decode_page_cursor,
    encode_page_cursor,
    load_payload,
    optional_text,
    page_limit,
    reject_unknown,
    required_id,
    required_text,
    validate_record_text,
)


def _open_blocker(
    payload: dict[str, Any],
    *,
    automatic_assessment: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Open one normalized condition after any trusted automatic classification."""

    reject_unknown(payload, {"task_revision_id", "category", "title", "summary", "body"})
    task_revision_id = required_id(payload, "task_revision_id")
    if automatic_assessment is None:
        category = _category(payload.get("category"))
    else:
        category = automatic_assessment["category"]
        supplied_category = payload.get("category")
        if supplied_category is not None and supplied_category != category:
            _deny(
                "DENIED_BLOCKER_AUTOMATIC_CLASSIFICATION",
                automatic_basis=automatic_assessment["automatic_basis"],
                derived_category=category,
                supplied_category=supplied_category,
            )
    title = required_text(payload, "title")
    summary = required_text(payload, "summary")
    body = optional_text(payload, "body")
    validate_text_fields({"title": title, "summary": summary, "body": body}, record_type="blocker")
    blocker_id, event_id, created_at = new_id("blk"), new_id("ble"), now()
    provenance = creator_provenance().as_dict()

    def operation(conn: Any, _attempt: int) -> dict[str, Any]:
        _validate_active_task(conn, _task_revision(conn, task_revision_id))
        duplicate = conn.execute(
            "SELECT id,state FROM blocker WHERE task_revision_id=? "
            "AND category=? AND title=? AND summary=? AND body=? ORDER BY created_at,id LIMIT 1",
            (task_revision_id, category, title, summary, body),
        ).fetchone()
        if duplicate is not None:
            _deny("DENIED_BLOCKER_DUPLICATE", existing_id=duplicate[0], existing_state=duplicate[1])
        event_hash = _event_hash(
            event_id=event_id,
            blocker_id=blocker_id,
            event_number=1,
            created_at=created_at,
            event_kind="opened",
            summary=summary,
            previous_hash=None,
            provenance=provenance,
        )
        content_hash = _head_hash(
            blocker_id=blocker_id,
            task_revision_id=task_revision_id,
            created_at=created_at,
            updated_at=created_at,
            category=category,
            state="open",
            title=title,
            summary=summary,
            body=body,
            current_event_id=event_id,
            current_event_hash=event_hash,
            provenance=provenance,
        )
        conn.execute(
            "INSERT INTO blocker "
            "(id,task_revision_id,created_at,updated_at,category,state,title,summary,body,"
            "current_event_id,content_hash,model_execution_id,machine_id_hash,creator_kind) "
            "VALUES (?,?,?,?,?,'open',?,?,?,?,?,?,?,?)",
            (
                blocker_id,
                task_revision_id,
                created_at,
                created_at,
                category,
                title,
                summary,
                body,
                event_id,
                content_hash,
                provenance["model_execution_id"],
                provenance["machine_id_hash"],
                provenance["creator_kind"],
            ),
        )
        _insert_event(
            conn,
            event_id=event_id,
            blocker_id=blocker_id,
            event_number=1,
            created_at=created_at,
            event_kind="opened",
            summary=summary,
            event_hash=event_hash,
            previous_hash=None,
            provenance=provenance,
        )
        result = {
            "status": "OK",
            "id": blocker_id,
            "revision_id": event_id,
            "event_id": event_id,
            "content_hash": content_hash,
            "state": "open",
            "task_revision_id": task_revision_id,
            "category": category,
        }
        return result

    return write_tx(operation)


def open_blocker(payload: dict[str, Any]) -> dict[str, Any]:
    """Open one manually classified blocker condition."""

    return _open_blocker(payload)


def open_automatic_blocker(payload: dict[str, Any], automatic_basis: str) -> dict[str, Any]:
    """Open only one of the objectively blocking automatic classifications."""

    assessment = classify_automatic_blocker(automatic_basis)
    if not assessment["qualified"]:
        _deny(
            "DENIED_BLOCKER_AUTOMATIC_CLASSIFICATION",
            assessment=assessment,
            allowed=sorted(AUTOMATIC_BLOCKER_BASES),
            excluded=sorted(NON_BLOCKER_CLASSIFICATIONS),
        )
    return _open_blocker(payload, automatic_assessment=assessment)

def _transition(blocker_id: str, payload: dict[str, Any], action: str) -> dict[str, Any]:
    from kaizen_components.blocker_evaluations import bind_resolution_evaluation, resolution_evaluation

    reject_unknown(payload, _MUTATION_FIELDS | ({"evaluation_id"} if action == "resolve" else set()))
    summary = required_text(payload, "summary")
    validate_record_text(summary, "", record_type="blocker")
    transitions = {
        "resolve": ("open", "resolved", "resolved"),
        "reopen": ("resolved", "open", "reopened"),
        "supersede": ("open", "superseded", "superseded"),
    }
    source_state, target_state, event_kind = transitions[action]
    event_id, created_at, provenance = new_id("ble"), now(), creator_provenance().as_dict()

    def operation(conn: Any, _attempt: int) -> dict[str, Any]:
        head = _expected_head(conn, blocker_id, payload)
        if head["state"] != source_state:
            _deny(
                "DENIED_BLOCKER_TRANSITION_INVALID",
                id=blocker_id,
                action=action,
                current_state=head["state"],
                required_state=source_state,
            )
        if action == "reopen":
            # Reopening reinstates an unmet condition, so the original exact task revision must
            # still describe open work.
            _validate_active_task(conn, _task_revision(conn, head["task_revision_id"]))
        evaluation = resolution_evaluation(conn, head, payload) if action == "resolve" else None
        event_number, previous_hash = _event_number_and_hash(conn, blocker_id)
        event_hash = _event_hash(
            event_id=event_id,
            blocker_id=blocker_id,
            event_number=event_number,
            created_at=created_at,
            event_kind=event_kind,
            summary=summary,
            previous_hash=previous_hash,
            provenance=provenance,
        )
        content_hash = _head_hash(
            blocker_id=blocker_id,
            task_revision_id=head["task_revision_id"],
            created_at=head["created_at"],
            updated_at=created_at,
            category=head["category"],
            state=target_state,
            title=head["title"],
            summary=head["summary"],
            body=head["body"],
            current_event_id=event_id,
            current_event_hash=event_hash,
            provenance=provenance,
        )
        _insert_event(
            conn,
            event_id=event_id,
            blocker_id=blocker_id,
            event_number=event_number,
            created_at=created_at,
            event_kind=event_kind,
            summary=summary,
            event_hash=event_hash,
            previous_hash=previous_hash,
            provenance=provenance,
        )
        if evaluation is not None:
            bind_resolution_evaluation(conn, event_id, event_hash, evaluation)
        updated = conn.execute(
            "UPDATE blocker SET updated_at=?,state=?,current_event_id=?,content_hash=?,model_execution_id=?,"
            "machine_id_hash=?,creator_kind=? WHERE id=? AND state=? AND current_event_id=?",
            (
                created_at,
                target_state,
                event_id,
                content_hash,
                provenance["model_execution_id"],
                provenance["machine_id_hash"],
                provenance["creator_kind"],
                blocker_id,
                source_state,
                head["current_event_id"],
            ),
        )
        if getattr(updated, "rowcount", 1) != 1:
            _deny("DENIED_BLOCKER_STATE_CHANGED", id=blocker_id)
        result = {
            "status": "OK",
            "id": blocker_id,
            "revision_id": event_id,
            "event_id": event_id,
            "content_hash": content_hash,
            "state": target_state,
        }
        return result

    return write_tx(operation)

def resolve_blocker(blocker_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    return _transition(blocker_id, payload, "resolve")

def reopen_blocker(blocker_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    return _transition(blocker_id, payload, "reopen")

def supersede_blocker(blocker_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    return _transition(blocker_id, payload, "supersede")


def _reduced_events(rows: list[tuple[Any, ...]]) -> tuple[list[dict[str, Any]], str | None, bool]:
    events: list[dict[str, Any]] = []
    previous_hash: str | None = None
    state: str | None = None
    valid = True
    for row in rows:
        event: dict[str, Any] = dict(zip(_EVENT_COLUMNS, row, strict=True))
        event["linked"] = event["previous_hash"] == previous_hash
        transition_valid = True
        if event["event_kind"] == "opened":
            transition_valid = state is None and int(event["event_number"]) == 1
            state = "open" if transition_valid else state
        elif event["event_kind"] == "resolved":
            transition_valid = state == "open"
            state = "resolved" if transition_valid else state
        elif event["event_kind"] == "reopened":
            transition_valid = state == "resolved"
            state = "open" if transition_valid else state
        elif event["event_kind"] == "superseded":
            transition_valid = state == "open"
            state = "superseded" if transition_valid else state
        else:
            transition_valid = False
        event["transition_valid"] = transition_valid
        valid = valid and event["linked"] and transition_valid
        previous_hash = event["content_hash"]
        events.append(event)
    return events, state, valid

def read_blocker(blocker_id: str) -> dict[str, Any]:
    from kaizen_components.blocker_evaluations import resolution_evaluations

    def reader(conn: Any) -> dict[str, Any]:
        head = _head_row(conn, blocker_id)
        event_rows = conn.execute(
            f"SELECT {','.join(_EVENT_COLUMNS)} FROM blocker_event WHERE blocker_id=? "
            "ORDER BY event_number,id",
            (blocker_id,),
        ).fetchall()
        events, reduced_state, chain_ok = _reduced_events(list(event_rows))
        last_event_id = events[-1]["id"] if events else None
        evidence = resolution_evaluations(conn, blocker_id)
        return {
            "status": "OK",
            "record": head,
            "events": events,
            "event_chain_ok": bool(events) and chain_ok,
            "state_consistent": reduced_state == head["state"],
            "current_event_consistent": last_event_id == head["current_event_id"],
            **({"resolution_evaluations": evidence} if evidence else {}),
        }

    return read_retry(reader)

def list_blockers(payload: dict[str, Any], limit: int = 100) -> dict[str, Any]:
    reject_unknown(payload, {"task_revision_id", "state", "category", "cursor"})
    clauses: list[str] = []
    parameters: list[Any] = []
    filters: dict[str, Any] = {}
    if "task_revision_id" in payload:
        value = required_id(payload, "task_revision_id")
        clauses.append("task_revision_id=?")
        parameters.append(value)
        filters["task_revision_id"] = value
    if "state" in payload:
        value = _state(payload["state"], "state")
        clauses.append("state=?")
        parameters.append(value)
        filters["state"] = value
    if "category" in payload:
        value = _category(payload["category"])
        clauses.append("category=?")
        parameters.append(value)
        filters["category"] = value
    bounded = page_limit(limit)
    scope = f"blockers:{utc_text_hash(filters)}"
    after = decode_page_cursor(payload.get("cursor"), scope=scope, value_count=2)
    if after is not None:
        if not all(isinstance(value, str) and value for value in after):
            _deny(
                "DENIED_CURSOR_INVALID",
                scope=scope,
                required_action=word('runtime.adapt.records.blocker_cursor'),
            )
        clauses.append("(created_at > ? OR (created_at = ? AND id > ?))")
        parameters.extend((after[0], after[0], after[1]))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""

    def reader(conn: Any) -> dict[str, Any]:
        rows = conn.execute(
            "SELECT id,task_revision_id,category,state,title,summary,current_event_id,"
            f"created_at,updated_at,content_hash FROM blocker{where} ORDER BY created_at,id LIMIT ?",
            (*parameters, bounded + 1),
        ).fetchall()
        columns = (
            "id",
            "task_revision_id",
            "category",
            "state",
            "title",
            "summary",
            "current_event_id",
            "created_at",
            "updated_at",
            "content_hash",
        )
        has_more = len(rows) > bounded
        page = rows[:bounded]
        records = [dict(zip(columns, row, strict=True)) for row in page]
        next_cursor = (
            encode_page_cursor(scope, [page[-1][7], page[-1][0]])
            if has_more and page
            else None
        )
        return {
            "status": "OK",
            "records": records,
            "count": len(records),
            "filters": filters,
            "has_more": has_more,
            "next_cursor": next_cursor,
        }

    return read_retry(reader)

def blocker_command(args: Any) -> dict[str, Any]:
    action = str(getattr(args, "action", None) or "").strip().lower().replace("_", "-")
    payload = load_payload(args)
    if action == "open":
        return open_blocker(payload)
    if action == "list":
        return list_blockers(payload, page_limit(getattr(args, "limit", None)))
    blocker_id = getattr(args, "id", None)
    if not isinstance(blocker_id, str) or not blocker_id.strip():
        _deny("DENIED_ID_REQUIRED", required_action=word('runtime.adapt.records.blocker_id', flag_id=flag('--id')))
    blocker_id = blocker_id.strip()
    if action == "read":
        reject_unknown(payload, ())
        return read_blocker(blocker_id)
    if action == "resolve":
        return resolve_blocker(blocker_id, payload)
    if action == "reopen":
        return reopen_blocker(blocker_id, payload)
    if action == "supersede":
        return supersede_blocker(blocker_id, payload)
    _deny(
        "DENIED_ACTION_INVALID",
        action=action,
        allowed=["open", "resolve", "reopen", "supersede", "read", "list"],
    )

__all__ = ['AUTOMATIC_BLOCKER_BASES', 'NON_BLOCKER_CLASSIFICATIONS', 'blocker_command', 'classify_automatic_blocker', 'list_blockers', 'open_automatic_blocker', 'open_blocker', 'read_blocker', 'reopen_blocker', 'resolve_blocker', 'supersede_blocker']
