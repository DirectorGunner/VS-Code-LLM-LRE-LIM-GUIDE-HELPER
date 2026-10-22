"""Bounded reads and the owner-settable mutation over the Kaizen-driven session chain.

``check`` answers status, listings, and one-session detail. ``search`` reads message text, which
``check`` cannot. ``mutate`` sets the two columns an owner actually owns on a session row: its
state, through a closed set of admitted transitions, and its rating.

No ``reconcile`` exists here on purpose. The chain is written by Kaizen's own lifecycle, so link
integrity is already `verify database check --integrity`, and a second repair verb would be an
unowned second authority.
"""

from __future__ import annotations

from kaizen_components.language_text import flag, word

from typing import Any, NoReturn

from ..db import now, read_retry, write_tx
from ..denials import KaizenDenied
from ..hashing import utc_text_hash
from ..planning_support import (
    creator_provenance,
    reject_unknown,
)

MAX_SESSION_IDS = 42
DEFAULT_LIMIT = 50
SESSION_STATES = ("open", "closed", "canceled", "failed")
# `open` is not settable because only the lifecycle opens a session, and `failed` is not settable
# because it records what happened rather than what was chosen.
SETTABLE_STATES = ("closed", "canceled")
# The column's own vocabulary, at `db_schema_additive.py:113`. `clear` removes a rating, which the
# column admits as NULL and which nothing else can express.
RATINGS = ("poor", "acceptable", "excellent")
CLEAR_RATING = "clear"
_SUMMARY = ("id", "created_at", "task_id", "controller", "mode", "engine", "harness_id", "state",
            "title",
            "user_rating", "cwd", "git_branch", "summary")


def _deny(code: str, **fields: Any) -> NoReturn:
    raise KaizenDenied(code, fields, exit_code=2)


def _session_ids(value: Any) -> list[str]:
    ids = [item.strip() for item in str(value).split(",") if item.strip()]
    if not ids:
        _deny("DENIED_SESSION_ID_REQUIRED",
              required_action=word('runtime.manage.session.ids_required', flag_by_session_id=flag('--by_session_id')))
    if len(ids) > MAX_SESSION_IDS:
        _deny("DENIED_SESSION_ID_LIMIT", supplied=len(ids), maximum=MAX_SESSION_IDS,
              required_action=word('runtime.manage.session.ids_limit', MAX_SESSION_IDS=f'{MAX_SESSION_IDS}'))
    return ids


def _rows(conn: Any, sql: str, values: tuple, columns: tuple[str, ...]) -> list[dict[str, Any]]:
    return [dict(zip(columns, row)) for row in conn.execute(sql, values).fetchall()]


def _counts(conn: Any, session_id: str) -> dict[str, int]:
    """Child-row counts for one session, which is what makes the chain's shape visible."""
    direct = ("session_turn", "session_message", "session_plan", "session_task", "session_goal",
              "session_gotcha", "session_learning", "session_learned", "model_execution",
              "operation_receipt", "approval_requests", "user_instructions")
    counts = {table: int(conn.execute(
        f"SELECT COUNT(*) FROM {table} WHERE session_id = ?", (session_id,)).fetchone()[0])
        for table in direct}
    counts["session_message_text_segment"] = int(conn.execute(
        "SELECT COUNT(*) FROM session_message_text_segment s "
        "JOIN session_message m ON m.id = s.message_id WHERE m.session_id = ?",
        (session_id,)).fetchone()[0])
    return counts


def _timeline(conn: Any, session_id: str) -> list[dict[str, Any]]:
    """Turn and message order for one session, turns first and their messages beneath."""
    turn_columns = ("id", "turn_number", "accepted_at", "completed_at", "turn_state",
                    "terminal_code")
    turns = _rows(conn, f"SELECT {', '.join(turn_columns)} FROM session_turn "
                        "WHERE session_id = ? ORDER BY turn_number",
                  (session_id,), turn_columns)
    message_columns = ("id", "turn_id", "message_number", "role", "created_at", "message_state",
                       "segment_count")
    messages = _rows(conn, f"SELECT {', '.join(message_columns)} FROM session_message "
                           "WHERE session_id = ? ORDER BY message_number",
                     (session_id,), message_columns)
    by_turn: dict[str, list[dict[str, Any]]] = {}
    for message in messages:
        by_turn.setdefault(str(message["turn_id"]), []).append(message)
    for turn in turns:
        turn["messages"] = by_turn.pop(str(turn["id"]), [])
    orphaned = [message for group in by_turn.values() for message in group]
    if orphaned:
        turns.append({"id": None, "turn_number": None, "turn_state": "unlinked",
                      "messages": orphaned})
    return turns


def _by_ids(conn: Any, ids: list[str], timeline: bool) -> list[dict[str, Any]]:
    markers = ", ".join("?" for _ in ids)
    found = _rows(conn, f"SELECT {', '.join(_SUMMARY)} FROM kaizen_agent_sessions "
                        f"WHERE id IN ({markers})", tuple(ids), _SUMMARY)
    for row in found:
        row["row_counts"] = _counts(conn, str(row["id"]))
        if timeline:
            row["timeline"] = _timeline(conn, str(row["id"]))
    return found


def check_kaizen_sessions(payload: dict[str, Any]) -> dict[str, Any]:
    """The rich read. Every argument composes with ``--in_state`` and the harness anchor."""
    reject_unknown(payload, ("by_session_id", "by_task_id", "list_recent", "total", "in_state",
                             "timeline", "harness_id"))
    state = payload.get("in_state")
    if state is not None and state not in SESSION_STATES:
        _deny("DENIED_SESSION_STATE_UNKNOWN", in_state=state, allowed=list(SESSION_STATES),
              required_action=word('runtime.manage.session.check_state', value=f"{', '.join(SESSION_STATES)}", flag_in_state=flag('--in_state')))
    timeline = bool(payload.get("timeline", False))
    narrowing = [(column, value) for column, value
                 in (("state", state), ("harness_id", payload.get("harness_id"))) if value]
    state_clause = "".join(f" AND {column} = ?" for column, _value in narrowing)
    state_only = (" WHERE " + " AND ".join(f"{column} = ?" for column, _value in narrowing)
                  if narrowing else "")
    state_values = tuple(value for _column, value in narrowing)
    result: dict[str, Any] = {"status": "OK"}

    def reader(conn: Any) -> dict[str, Any]:
        asked = False
        if payload.get("by_session_id"):
            asked = True
            found = _by_ids(conn, _session_ids(payload["by_session_id"]), timeline)
            result["sessions"] = found
            result["found"] = len(found)
        elif timeline:
            _deny("DENIED_TIMELINE_TARGET_REQUIRED",
                  required_action=word('runtime.manage.session.timeline_target', flag_by_session_id=flag('--by_session_id')))
        if payload.get("by_task_id"):
            asked = True
            result["by_task"] = _rows(
                conn, f"SELECT {', '.join(_SUMMARY)} FROM kaizen_agent_sessions "
                      f"WHERE task_id = ?{state_clause} ORDER BY created_at DESC",
                (payload["by_task_id"], *state_values), _SUMMARY)
        if payload.get("list_recent"):
            asked = True
            result["recent"] = _rows(
                conn, f"SELECT {', '.join(_SUMMARY)} FROM kaizen_agent_sessions "
                      f"{state_only} ORDER BY created_at DESC, id DESC LIMIT ?",
                (*state_values, int(payload["list_recent"])), _SUMMARY)
        if payload.get("total") or not asked:
            result["totals"] = _state_totals(conn, state, payload.get("harness_id"))
        return result

    return read_retry(reader)


def _state_totals(conn: Any, state: str | None, harness_id: str | None = None) -> dict[str, int]:
    scope, values = ("", ()) if not harness_id else (" WHERE harness_id = ?", (harness_id,))
    rows = conn.execute(
        f"SELECT state, COUNT(*) FROM kaizen_agent_sessions{scope} GROUP BY state", values
    ).fetchall()
    totals = {str(row[0]): int(row[1]) for row in rows}
    if state is not None:
        return {state: totals.get(state, 0)}
    totals["all"] = sum(totals.values())
    return totals


def search_kaizen_sessions(payload: dict[str, Any]) -> dict[str, Any]:
    """Text search across message segments, newest first."""
    reject_unknown(payload, ("search_text", "by_session_id", "limit", "state", "harness_id",
                             ))
    text = payload.get("search_text")
    if not isinstance(text, str) or not text.strip():
        _deny("DENIED_SEARCH_TEXT_REQUIRED",
              required_action=word('runtime.manage.session.search_text', flag_query=flag('--query')))
    session_id = payload.get("by_session_id")
    state = payload.get("state")
    if state is not None and state not in SESSION_STATES:
        _deny("DENIED_SESSION_STATE_UNKNOWN", state=state, allowed=list(SESSION_STATES),
              required_action=word('runtime.manage.session.search_state', value=f"{', '.join(SESSION_STATES)}", flag_status=flag('--status')))
    harness_id = payload.get("harness_id")
    limit = int(payload.get("limit") or DEFAULT_LIMIT)
    columns = ("session_id", "message_id", "message_number", "role", "segment_number",
               "created_at", "text")

    def reader(conn: Any) -> dict[str, Any]:
        clause, values = "", [f"%{text.strip()}%"]
        if session_id:
            clause += " AND m.session_id = ?"
            values.append(session_id)
        if state is not None:
            clause += " AND k.state = ?"
            values.append(state)
        if harness_id:
            clause += " AND k.harness_id = ?"
            values.append(harness_id)
        matches = _rows(
            conn,
            "SELECT m.session_id, m.id, m.message_number, m.role, s.segment_number, "
            "s.created_at, s.text FROM session_message_text_segment s "
            "JOIN session_message m ON m.id = s.message_id "
            "JOIN kaizen_agent_sessions k ON k.id = m.session_id "
            f"WHERE s.text LIKE ?{clause} "
            "ORDER BY s.created_at DESC, s.segment_number DESC LIMIT ?",
            (*values, limit), columns)
        return {"status": "OK", "search_text": text.strip(), "matches": matches,
                "count": len(matches), "limit": limit}

    return read_retry(reader)


def mutate_kaizen_session(payload: dict[str, Any]) -> dict[str, Any]:
    """Set the owner-settable columns on one session row."""
    reject_unknown(payload, ("by_session_id", "change_state", "change_rating"))
    session_id = payload.get("by_session_id")
    if not isinstance(session_id, str) or not session_id.strip():
        _deny("DENIED_SESSION_ID_REQUIRED",
              required_action=word('runtime.manage.session.mutation_target'))
    session_id = session_id.strip()
    state = payload.get("change_state")
    rating = payload.get("change_rating")
    if state is None and rating is None:
        _deny("DENIED_MUTATION_EMPTY",
              required_action=word('runtime.manage.session.mutation_empty'))
    if state is not None and state not in SETTABLE_STATES:
        _deny("DENIED_SESSION_STATE_NOT_SETTABLE", change_state=state,
              allowed=list(SETTABLE_STATES),
              required_action=word('runtime.manage.session.state_not_settable', value=f"{word('runtime.manage.session.choice_or').join(SETTABLE_STATES)}"))
    rating_value = _rating(rating)

    def operation(conn: Any, _attempt: int) -> dict[str, Any]:
        if conn.execute("SELECT 1 FROM kaizen_agent_sessions WHERE id = ?",
                        (session_id,)).fetchone() is None:
            _deny("DENIED_SESSION_NOT_FOUND", by_session_id=session_id,
                  required_action=word('runtime.manage.session.durable_missing'))
        stamped = now()
        changes: dict[str, Any] = {}
        if state is not None:
            changes["state"] = state
        if rating_value is not None:
            changes["user_rating"] = rating_value or None
            changes["user_rating_updated_at"] = stamped if rating_value else None
        assignments = ", ".join(f"{key} = ?" for key in changes)
        conn.execute(
            f"UPDATE kaizen_agent_sessions SET {assignments} WHERE id = ?",
            (*changes.values(), session_id))
        result = {"status": "OK", "session_id": session_id,
                "changed": changes}
        return result

    return write_tx(operation)


def _rating(value: Any) -> str | None:
    """Normalize the rating argument to what the column stores, or ``None`` for no change."""
    if value is None:
        return None
    text = str(value).strip().lower()
    if text == CLEAR_RATING:
        return ""
    if text not in RATINGS:
        _deny("DENIED_SESSION_RATING_INVALID", change_rating=value,
              allowed=[*RATINGS, CLEAR_RATING],
              required_action=word('runtime.manage.session.rating_invalid', value=f"{', '.join(RATINGS)}", CLEAR_RATING=f'{CLEAR_RATING}'))
    return text


__all__ = ["check_kaizen_sessions", "mutate_kaizen_session", "search_kaizen_sessions"]
