"""Typed controlled-session turns and the composed controlled request.

This module deliberately has no public transaction wrapper and no generic event writer.  Its
connection-scoped services are composed by the owning request transaction after that transaction has
created or resolved the ``kaizen_agent_sessions`` conversation envelope.
"""

from __future__ import annotations

from typing import Any

from kaizen_components.language_text import word
from .db import new_id, now
from .denials import KaizenDenied
from .model_execution_records import (
    ModelExecutionOperation,
    create_model_execution_conn,
)
from .redaction import assert_redacted
from .session_conversation_support import (
    _MAX_SEGMENT_CODEPOINTS,
    _fetch_turn_conn,
    _optional_text,
    _page,
    _provenance,
    _required_text,
    _sha256,
    _turn_hash,
)
from .session_message_records import (
    append_session_message_text_conn,
    create_session_message_conn,
    finalize_session_message_conn,
)


_TERMINAL_STATES = frozenset(("completed", "failed", "canceled"))


def create_session_turn_conn(
    conn: Any,
    *,
    session_id: str,
    client_request_id: str,
    request_sha256: str,
) -> dict[str, Any]:
    """Create one accepted user-turn grouping on the caller's transaction."""

    session_id = _required_text(session_id, "session_id", maximum=200)
    client_request_id = _required_text(client_request_id, "client_request_id", maximum=200)
    request_sha256 = _sha256(request_sha256, "request_sha256")
    session = conn.execute(
        "SELECT controller FROM kaizen_agent_sessions WHERE id=?", (session_id,)
    ).fetchone()
    if session is None:
        raise KaizenDenied(
            "DENIED_RECORD_NOT_FOUND", {"id": session_id, "table": "kaizen_agent_sessions"}, exit_code=1
        )
    if session[0] != "kaizen_controlled":
        raise KaizenDenied(
            "DENIED_SESSION_NOT_KAIZEN_CONTROLLED",
            {"session_id": session_id, "controller": session[0]},
            exit_code=2,
        )
    active = conn.execute(
        "SELECT id FROM session_turn WHERE session_id=? AND turn_state='running'",
        (session_id,),
    ).fetchone()
    if active is not None:
        raise KaizenDenied(
            "DENIED_SESSION_TURN_ALREADY_RUNNING",
            {"session_id": session_id, "turn_id": active[0]},
            exit_code=2,
        )
    prior_request = conn.execute(
        "SELECT id,request_sha256 FROM session_turn WHERE client_request_id=?",
        (client_request_id,),
    ).fetchone()
    if prior_request is not None:
        raise KaizenDenied(
            "DENIED_SESSION_REQUEST_ALREADY_RECORDED",
            {
                "client_request_id": client_request_id,
                "turn_id": prior_request[0],
                "same_request": prior_request[1] == request_sha256,
                "required_action": word('runtime.core.required_action.inspect_recorded_turn_replay'),
            },
            exit_code=2,
        )
    tail = conn.execute(
        "SELECT COALESCE(MAX(turn_number),0) FROM session_turn WHERE session_id=?",
        (session_id,),
    ).fetchone()
    turn_number = int(tail[0]) + 1
    turn_id, accepted_at = new_id("turn"), now()
    provenance = _provenance()
    record = {
        "id": turn_id,
        "session_id": session_id,
        "turn_number": turn_number,
        "client_request_id": client_request_id,
        "request_sha256": request_sha256,
        "accepted_at": accepted_at,
        "completed_at": None,
        "turn_state": "running",
        "terminal_code": None,
        "terminal_summary": None,
        "content_hash": "",
        **provenance,
    }
    record["content_hash"] = _turn_hash(record)
    conn.execute(
        "INSERT INTO session_turn "
        "(id,session_id,turn_number,client_request_id,request_sha256,accepted_at,completed_at,"
        "turn_state,terminal_code,terminal_summary,content_hash,creator_model_execution_id,"
        "machine_id_hash,creator_kind) VALUES (?,?,?,?,?,?,NULL,'running',NULL,NULL,?,?,?,?)",
        (
            turn_id,
            session_id,
            turn_number,
            client_request_id,
            request_sha256,
            accepted_at,
            record["content_hash"],
            provenance["creator_model_execution_id"],
            provenance["machine_id_hash"],
            provenance["creator_kind"],
        ),
    )
    return record


def create_controlled_turn_conn(
    conn: Any,
    *,
    session_id: str,
    client_request_id: str,
    request_sha256: str,
    user_text: str,
    model_id: str,
    model_request_sha256: str,
    operation: ModelExecutionOperation,
) -> dict[str, Any]:
    """Create the normalized initial facts for one accepted controlled-session request.

    The owning request service calls this after creating/resolving the conversation envelope on the
    same connection.  A single outer transaction can therefore commit its request row, session,
    turn, complete user message, prepared model execution, and typed attachments together.
    """

    if not isinstance(user_text, str) or not user_text.strip():
        raise KaizenDenied(
            "DENIED_REQUIRED_FIELDS",
            {"fields": ["user_text"], "required_action": word('runtime.core.required_action.supply_accepted_user_message')},
            exit_code=2,
        )
    turn = create_session_turn_conn(
        conn,
        session_id=session_id,
        client_request_id=client_request_id,
        request_sha256=request_sha256,
    )
    user_message = create_session_message_conn(
        conn,
        session_id=session_id,
        turn_id=turn["id"],
        role="user",
    )
    for offset in range(0, len(user_text), _MAX_SEGMENT_CODEPOINTS):
        append_session_message_text_conn(
            conn,
            user_message["id"],
            user_text[offset : offset + _MAX_SEGMENT_CODEPOINTS],
        )
    user_message = finalize_session_message_conn(
        conn, user_message["id"], terminal_state="complete"
    )
    execution = create_model_execution_conn(
        conn,
        session_id=session_id,
        turn_id=turn["id"],
        model_id=model_id,
        request_sha256=model_request_sha256,
        operation=operation,
    )
    return {
        "status": "OK",
        "session_id": session_id,
        "turn": turn,
        "user_message": user_message,
        "model_execution": execution,
    }


def finalize_session_turn_conn(
    conn: Any,
    turn_id: str,
    *,
    terminal_state: str,
    terminal_summary: str,
    terminal_code: str | None = None,
) -> dict[str, Any]:
    """Close a turn only after all of its typed messages and invocations are terminal."""

    turn_id = _required_text(turn_id, "turn_id", maximum=200)
    terminal_state = _required_text(terminal_state, "terminal_state")
    if terminal_state not in _TERMINAL_STATES:
        raise KaizenDenied(
            "DENIED_SESSION_TURN_TERMINAL_STATE",
            {"terminal_state": terminal_state, "allowed": sorted(_TERMINAL_STATES)},
            exit_code=2,
        )
    terminal_summary = _required_text(terminal_summary, "terminal_summary", maximum=1000)
    terminal_code = _optional_text(terminal_code, "terminal_code", maximum=120)
    assert_redacted(
        {"terminal_code": terminal_code or "", "terminal_summary": terminal_summary}
    )
    turn = _fetch_turn_conn(conn, turn_id)
    if turn is None:
        raise KaizenDenied(
            "DENIED_RECORD_NOT_FOUND", {"id": turn_id, "table": "session_turn"}, exit_code=1
        )
    if turn["turn_state"] != "running":
        stored = (turn["turn_state"], turn["terminal_code"], turn["terminal_summary"])
        expected = (terminal_state, terminal_code, terminal_summary)
        if stored != expected:
            raise KaizenDenied(
                "DENIED_SESSION_TURN_TERMINAL_CONFLICT",
                {"turn_id": turn_id, "stored_state": stored[0]},
                exit_code=2,
            )
        return {"status": "OK", **turn, "unchanged": True}
    active_execution = conn.execute(
        "SELECT id FROM model_execution WHERE turn_id=? "
        "AND execution_state IN ('prepared','running') ORDER BY created_at,id LIMIT 1",
        (turn_id,),
    ).fetchone()
    if active_execution is not None:
        raise KaizenDenied(
            "DENIED_SESSION_TURN_EXECUTION_ACTIVE",
            {"turn_id": turn_id, "model_execution_id": active_execution[0]},
            exit_code=2,
        )
    streaming_message = conn.execute(
        "SELECT id FROM session_message WHERE turn_id=? AND message_state='streaming' "
        "ORDER BY message_number LIMIT 1",
        (turn_id,),
    ).fetchone()
    if streaming_message is not None:
        raise KaizenDenied(
            "DENIED_SESSION_TURN_MESSAGE_ACTIVE",
            {"turn_id": turn_id, "message_id": streaming_message[0]},
            exit_code=2,
        )
    previous_hash = turn["content_hash"]
    turn.update(
        {
            "completed_at": now(),
            "turn_state": terminal_state,
            "terminal_code": terminal_code,
            "terminal_summary": terminal_summary,
        }
    )
    turn["content_hash"] = _turn_hash(turn)
    conn.execute(
        "UPDATE session_turn SET completed_at=?,turn_state=?,terminal_code=?,terminal_summary=?,"
        "content_hash=? WHERE id=? AND turn_state='running' AND content_hash=?",
        (
            turn["completed_at"],
            terminal_state,
            terminal_code,
            terminal_summary,
            turn["content_hash"],
            turn_id,
            previous_hash,
        ),
    )
    landed = _fetch_turn_conn(conn, turn_id)
    if landed is None or landed["content_hash"] != turn["content_hash"]:
        raise KaizenDenied(
            "DENIED_SESSION_TURN_CLOSE_CONFLICT", {"turn_id": turn_id}, exit_code=2
        )
    return {"status": "OK", **landed, "unchanged": False}


def read_session_turn_conn(conn: Any, turn_id: str) -> dict[str, Any]:
    """Read one turn header and bounded child counts without materializing message text."""

    turn_id = _required_text(turn_id, "turn_id", maximum=200)
    turn = _fetch_turn_conn(conn, turn_id)
    if turn is None:
        raise KaizenDenied(
            "DENIED_RECORD_NOT_FOUND", {"id": turn_id, "table": "session_turn"}, exit_code=1
        )
    message_count = int(
        conn.execute("SELECT COUNT(*) FROM session_message WHERE turn_id=?", (turn_id,)).fetchone()[0]
    )
    execution_count = int(
        conn.execute("SELECT COUNT(*) FROM model_execution WHERE turn_id=?", (turn_id,)).fetchone()[0]
    )
    return {
        "status": "OK",
        "turn": turn,
        "message_count": message_count,
        "model_execution_count": execution_count,
    }


def read_turn_model_executions_conn(
    conn: Any,
    turn_id: str,
    *,
    after_created_at: str = "",
    after_id: str = "",
    limit: int = 50,
) -> dict[str, Any]:
    """Read a bounded stable page of the one-to-many invocations for a turn."""

    turn_id = _required_text(turn_id, "turn_id", maximum=200)
    _, limit = _page(0, limit)
    if _fetch_turn_conn(conn, turn_id) is None:
        raise KaizenDenied(
            "DENIED_RECORD_NOT_FOUND", {"id": turn_id, "table": "session_turn"}, exit_code=1
        )
    if not isinstance(after_created_at, str) or not isinstance(after_id, str):
        raise KaizenDenied(
            "DENIED_PAGE_BOUND",
            {"fields": ["after_created_at", "after_id"], "expected": "strings"},
            exit_code=2,
        )
    fields = (
        "id",
        "created_at",
        "completed_at",
        "parent_model_execution_id",
        "model_id",
        "execution_role",
        "request_sha256",
        "request_delivery_state",
        "delivery_updated_at",
        "execution_state",
        "terminal_kind",
        "terminal_code",
        "terminal_summary",
        "terminal_message_id",
        "content_hash",
    )
    rows = conn.execute(
        f"SELECT {','.join(fields)} FROM model_execution WHERE turn_id=? "
        "AND (created_at>? OR (created_at=? AND id>?)) ORDER BY created_at,id LIMIT ?",
        (turn_id, after_created_at, after_created_at, after_id, limit),
    ).fetchall()
    executions = [dict(zip(fields, row, strict=True)) for row in rows]
    return {
        "status": "OK",
        "turn_id": turn_id,
        "model_executions": executions,
        "next_cursor": (
            {"created_at": executions[-1]["created_at"], "id": executions[-1]["id"]}
            if executions
            else None
        ),
    }


__all__ = [
    "create_controlled_turn_conn",
    "create_session_turn_conn",
    "finalize_session_turn_conn",
    "read_session_turn_conn",
    "read_turn_model_executions_conn",
]
