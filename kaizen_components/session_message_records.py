"""Normalized session message records and their exact ordered text segments.

The connection-scoped services here are composed by the owning request transaction after that
transaction has created or resolved the ``kaizen_agent_sessions`` conversation envelope and its turn.
Provider payloads, arbitrary JSON, hidden reasoning, and lifecycle catch-all data have no storage
surface here.
"""

from __future__ import annotations

import hashlib
from typing import Any

from kaizen_components.language_text import word
from .db import new_id, now
from .denials import KaizenDenied
from .hashing import utc_text_hash
from .redaction import assert_redacted
from .session_conversation_support import (
    _MAX_SEGMENT_CODEPOINTS,
    _fetch_turn_conn,
    _optional_text,
    _page,
    _provenance,
    _required_text,
)


_MAX_SEGMENTS_PER_MESSAGE = 65_535


_MESSAGE_FIELDS = (
    "id",
    "session_id",
    "turn_id",
    "message_number",
    "role",
    "model_execution_id",
    "created_at",
    "completed_at",
    "message_state",
    "terminal_code",
    "terminal_summary",
    "segment_count",
    "last_segment_hash",
    "content_hash",
    "creator_model_execution_id",
    "machine_id_hash",
    "creator_kind",
)


_MESSAGE_SELECT = ",".join(_MESSAGE_FIELDS)


_SEGMENT_FIELDS = (
    "id",
    "message_id",
    "segment_number",
    "created_at",
    "text",
    "text_sha256",
    "previous_hash",
    "content_hash",
    "creator_model_execution_id",
    "machine_id_hash",
    "creator_kind",
)


_SEGMENT_SELECT = ",".join(_SEGMENT_FIELDS)


def _fetch_message_conn(conn: Any, message_id: str) -> dict[str, Any] | None:
    row = conn.execute(
        f"SELECT {_MESSAGE_SELECT} FROM session_message WHERE id=?", (message_id,)
    ).fetchone()
    if row is None:
        return None
    record: dict[str, Any] = dict(zip(_MESSAGE_FIELDS, row, strict=True))
    if record["content_hash"] != _message_hash(record):
        raise KaizenDenied(
            "DENIED_SESSION_MESSAGE_HASH_MISMATCH",
            {"message_id": message_id, "required_action": word('runtime.core.required_action.repair_purge_row')},
            exit_code=2,
        )
    return record


def _message_hash(record: dict[str, Any]) -> str:
    return utc_text_hash(
        {
            "kind": "session_message",
            **{field: record[field] for field in _MESSAGE_FIELDS if field != "content_hash"},
        }
    )


def _segment_hash(record: dict[str, Any]) -> str:
    return utc_text_hash(
        {
            "kind": "session_message_text_segment",
            **{
                field: record[field]
                for field in _SEGMENT_FIELDS
                if field not in {"text", "content_hash"}
            },
        }
    )


def create_session_message_conn(
    conn: Any,
    *,
    session_id: str,
    turn_id: str,
    role: str,
    model_execution_id: str | None = None,
) -> dict[str, Any]:
    """Open one normalized user or assistant message for ordered text segments."""

    session_id = _required_text(session_id, "session_id", maximum=200)
    turn_id = _required_text(turn_id, "turn_id", maximum=200)
    role = _required_text(role, "role")
    if role not in {"user", "assistant"}:
        raise KaizenDenied(
            "DENIED_SESSION_MESSAGE_ROLE",
            {"role": role, "allowed": ["assistant", "user"]},
            exit_code=2,
        )
    turn = _fetch_turn_conn(conn, turn_id)
    if turn is None:
        raise KaizenDenied(
            "DENIED_RECORD_NOT_FOUND", {"id": turn_id, "table": "session_turn"}, exit_code=1
        )
    if turn["session_id"] != session_id or turn["turn_state"] != "running":
        raise KaizenDenied(
            "DENIED_SESSION_MESSAGE_TURN_MISMATCH",
            {
                "turn_id": turn_id,
                "expected_session_id": session_id,
                "actual_session_id": turn["session_id"],
                "turn_state": turn["turn_state"],
            },
            exit_code=2,
        )

    if role == "user":
        if model_execution_id is not None:
            raise KaizenDenied(
                "DENIED_USER_MESSAGE_MODEL_EXECUTION",
                {"required_action": word('runtime.core.required_action.omit_model_execution_id')},
                exit_code=2,
            )
        if conn.execute(
            "SELECT 1 FROM session_message WHERE turn_id=? AND role='user'", (turn_id,)
        ).fetchone() is not None:
            raise KaizenDenied(
                "DENIED_SESSION_TURN_USER_MESSAGE_EXISTS", {"turn_id": turn_id}, exit_code=2
            )
        provenance = _provenance()
    else:
        model_execution_id = _required_text(
            model_execution_id, "model_execution_id", maximum=200
        )
        execution = conn.execute(
            "SELECT session_id,turn_id,execution_state,machine_id_hash "
            "FROM model_execution WHERE id=?",
            (model_execution_id,),
        ).fetchone()
        if (
            execution is None
            or execution[0] != session_id
            or execution[1] != turn_id
            or execution[2] not in {"prepared", "running"}
        ):
            raise KaizenDenied(
                "DENIED_ASSISTANT_MESSAGE_EXECUTION_MISMATCH",
                {
                    "model_execution_id": model_execution_id,
                    "session_id": session_id,
                    "turn_id": turn_id,
                },
                exit_code=2,
            )
        provenance = {
            "creator_model_execution_id": model_execution_id,
            "machine_id_hash": execution[3],
            "creator_kind": "model",
        }

    tail = conn.execute(
        "SELECT COALESCE(MAX(message_number),0) FROM session_message WHERE turn_id=?", (turn_id,)
    ).fetchone()
    message_number = int(tail[0]) + 1
    message_id, created_at = new_id("msg"), now()
    record = {
        "id": message_id,
        "session_id": session_id,
        "turn_id": turn_id,
        "message_number": message_number,
        "role": role,
        "model_execution_id": model_execution_id,
        "created_at": created_at,
        "completed_at": None,
        "message_state": "streaming",
        "terminal_code": None,
        "terminal_summary": None,
        "segment_count": 0,
        "last_segment_hash": None,
        "content_hash": "",
        **provenance,
    }
    record["content_hash"] = _message_hash(record)
    conn.execute(
        "INSERT INTO session_message "
        "(id,session_id,turn_id,message_number,role,model_execution_id,created_at,completed_at,"
        "message_state,terminal_code,terminal_summary,segment_count,last_segment_hash,content_hash,"
        "creator_model_execution_id,machine_id_hash,creator_kind) "
        "VALUES (?,?,?,?,?,?,?,NULL,'streaming',NULL,NULL,0,NULL,?,?,?,?)",
        (
            message_id,
            session_id,
            turn_id,
            message_number,
            role,
            model_execution_id,
            created_at,
            record["content_hash"],
            provenance["creator_model_execution_id"],
            provenance["machine_id_hash"],
            provenance["creator_kind"],
        ),
    )
    return record


def append_session_message_text_conn(
    conn: Any,
    message_id: str,
    text: str,
) -> dict[str, Any]:
    """Append one exact bounded text segment and advance the message head."""

    message_id = _required_text(message_id, "message_id", maximum=200)
    if not isinstance(text, str) or not text:
        raise KaizenDenied(
            "DENIED_REQUIRED_FIELDS",
            {"fields": ["text"], "required_action": word('runtime.core.required_action.supply_nonempty_text_segment')},
            exit_code=2,
        )
    if len(text) > _MAX_SEGMENT_CODEPOINTS:
        raise KaizenDenied(
            "DENIED_SESSION_MESSAGE_SEGMENT_TOO_LARGE",
            {
                "maximum_codepoints": _MAX_SEGMENT_CODEPOINTS,
                "actual_codepoints": len(text),
                "required_action": word('runtime.core.required_action.split_text_ordered_bounded'),
            },
            exit_code=2,
        )
    assert_redacted({"session_message_text": text})
    message = _fetch_message_conn(conn, message_id)
    if message is None:
        raise KaizenDenied(
            "DENIED_RECORD_NOT_FOUND", {"id": message_id, "table": "session_message"}, exit_code=1
        )
    if message["message_state"] != "streaming":
        raise KaizenDenied(
            "DENIED_SESSION_MESSAGE_CLOSED",
            {"message_id": message_id, "message_state": message["message_state"]},
            exit_code=2,
        )
    tail = conn.execute(
        "SELECT segment_number,content_hash FROM session_message_text_segment "
        "WHERE message_id=? ORDER BY segment_number DESC LIMIT 1",
        (message_id,),
    ).fetchone()
    segment_number = 1 if tail is None else int(tail[0]) + 1
    if segment_number > _MAX_SEGMENTS_PER_MESSAGE:
        raise KaizenDenied(
            "DENIED_SESSION_MESSAGE_SEGMENT_LIMIT",
            {"message_id": message_id, "maximum_segments": _MAX_SEGMENTS_PER_MESSAGE},
            exit_code=2,
        )
    previous_hash = None if tail is None else str(tail[1])
    segment_id, created_at = new_id("seg"), now()
    text_sha256 = hashlib.sha256(text.encode("utf-8")).hexdigest()
    segment = {
        "id": segment_id,
        "message_id": message_id,
        "segment_number": segment_number,
        "created_at": created_at,
        "text": text,
        "text_sha256": text_sha256,
        "previous_hash": previous_hash,
        "content_hash": "",
        "creator_model_execution_id": message["creator_model_execution_id"],
        "machine_id_hash": message["machine_id_hash"],
        "creator_kind": message["creator_kind"],
    }
    segment["content_hash"] = _segment_hash(segment)
    conn.execute(
        "INSERT INTO session_message_text_segment "
        "(id,message_id,segment_number,created_at,text,text_sha256,previous_hash,content_hash,"
        "creator_model_execution_id,machine_id_hash,creator_kind) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        tuple(segment[field] for field in _SEGMENT_FIELDS),
    )
    previous_message_hash = message["content_hash"]
    message["segment_count"] = segment_number
    message["last_segment_hash"] = segment["content_hash"]
    message["content_hash"] = _message_hash(message)
    conn.execute(
        "UPDATE session_message SET segment_count=?,last_segment_hash=?,content_hash=? "
        "WHERE id=? AND message_state='streaming' AND content_hash=?",
        (
            segment_number,
            segment["content_hash"],
            message["content_hash"],
            message_id,
            previous_message_hash,
        ),
    )
    landed = _fetch_message_conn(conn, message_id)
    if landed is None or landed["content_hash"] != message["content_hash"]:
        raise KaizenDenied(
            "DENIED_SESSION_MESSAGE_UPDATE_CONFLICT",
            {"message_id": message_id},
            exit_code=2,
        )
    return segment


def finalize_session_message_conn(
    conn: Any,
    message_id: str,
    *,
    terminal_state: str,
    terminal_code: str | None = None,
    terminal_summary: str | None = None,
) -> dict[str, Any]:
    """Close one normalized message while retaining every partial text segment."""

    message_id = _required_text(message_id, "message_id", maximum=200)
    terminal_state = _required_text(terminal_state, "terminal_state")
    if terminal_state not in {"complete", "failed"}:
        raise KaizenDenied(
            "DENIED_SESSION_MESSAGE_TERMINAL_STATE",
            {"terminal_state": terminal_state, "allowed": ["complete", "failed"]},
            exit_code=2,
        )
    terminal_code = _optional_text(terminal_code, "terminal_code", maximum=120)
    if terminal_state == "complete":
        if terminal_code is not None or terminal_summary is not None:
            raise KaizenDenied(
                "DENIED_SESSION_MESSAGE_TERMINAL_FIELDS",
                {"required_action": word('runtime.core.required_action.omit_terminal_code_summary')},
                exit_code=2,
            )
        normalized_summary = None
    else:
        normalized_summary = _required_text(
            terminal_summary, "terminal_summary", maximum=1000
        )
        assert_redacted(
            {"terminal_code": terminal_code or "", "terminal_summary": normalized_summary}
        )
    message = _fetch_message_conn(conn, message_id)
    if message is None:
        raise KaizenDenied(
            "DENIED_RECORD_NOT_FOUND", {"id": message_id, "table": "session_message"}, exit_code=1
        )
    if message["message_state"] != "streaming":
        stored = (message["message_state"], message["terminal_code"], message["terminal_summary"])
        expected = (terminal_state, terminal_code, normalized_summary)
        if stored != expected:
            raise KaizenDenied(
                "DENIED_SESSION_MESSAGE_TERMINAL_CONFLICT",
                {"message_id": message_id, "stored_state": stored[0]},
                exit_code=2,
            )
        return {"status": "OK", **message, "unchanged": True}
    if int(message["segment_count"]) < 1:
        raise KaizenDenied(
            "DENIED_SESSION_MESSAGE_EMPTY",
            {"message_id": message_id, "required_action": word('runtime.core.required_action.append_normalized_text_closing')},
            exit_code=2,
        )
    previous_hash = message["content_hash"]
    message.update(
        {
            "completed_at": now(),
            "message_state": terminal_state,
            "terminal_code": terminal_code,
            "terminal_summary": normalized_summary,
        }
    )
    message["content_hash"] = _message_hash(message)
    conn.execute(
        "UPDATE session_message SET completed_at=?,message_state=?,terminal_code=?,"
        "terminal_summary=?,content_hash=? WHERE id=? AND message_state='streaming' AND content_hash=?",
        (
            message["completed_at"],
            terminal_state,
            terminal_code,
            normalized_summary,
            message["content_hash"],
            message_id,
            previous_hash,
        ),
    )
    landed = _fetch_message_conn(conn, message_id)
    if landed is None or landed["content_hash"] != message["content_hash"]:
        raise KaizenDenied(
            "DENIED_SESSION_MESSAGE_CLOSE_CONFLICT", {"message_id": message_id}, exit_code=2
        )
    return {"status": "OK", **landed, "unchanged": False}


def read_session_messages_conn(
    conn: Any,
    turn_id: str,
    *,
    after_message_number: int = 0,
    limit: int = 50,
) -> dict[str, Any]:
    """Read a bounded ordered page of message headers; segment text is paged separately."""

    turn_id = _required_text(turn_id, "turn_id", maximum=200)
    after_message_number, limit = _page(after_message_number, limit)
    if _fetch_turn_conn(conn, turn_id) is None:
        raise KaizenDenied(
            "DENIED_RECORD_NOT_FOUND", {"id": turn_id, "table": "session_turn"}, exit_code=1
        )
    rows = conn.execute(
        f"SELECT {_MESSAGE_SELECT} FROM session_message WHERE turn_id=? AND message_number>? "
        "ORDER BY message_number LIMIT ?",
        (turn_id, after_message_number, limit),
    ).fetchall()
    records = [dict(zip(_MESSAGE_FIELDS, row, strict=True)) for row in rows]
    return {
        "status": "OK",
        "turn_id": turn_id,
        "messages": records,
        "next_after_message_number": records[-1]["message_number"] if records else None,
    }


def read_session_message_segments_conn(
    conn: Any,
    message_id: str,
    *,
    after_segment_number: int = 0,
    limit: int = 100,
) -> dict[str, Any]:
    """Read one bounded ordered page of exact normalized text segments."""

    message_id = _required_text(message_id, "message_id", maximum=200)
    after_segment_number, limit = _page(after_segment_number, limit)
    message = _fetch_message_conn(conn, message_id)
    if message is None:
        raise KaizenDenied(
            "DENIED_RECORD_NOT_FOUND", {"id": message_id, "table": "session_message"}, exit_code=1
        )
    rows = conn.execute(
        f"SELECT {_SEGMENT_SELECT} FROM session_message_text_segment "
        "WHERE message_id=? AND segment_number>? ORDER BY segment_number LIMIT ?",
        (message_id, after_segment_number, limit),
    ).fetchall()
    segments: list[dict[str, Any]] = [dict(zip(_SEGMENT_FIELDS, row, strict=True)) for row in rows]
    if after_segment_number == 0:
        expected_previous_hash = None
    else:
        predecessor = conn.execute(
            "SELECT content_hash FROM session_message_text_segment "
            "WHERE message_id=? AND segment_number=?",
            (message_id, after_segment_number),
        ).fetchone()
        if predecessor is None:
            raise KaizenDenied(
                "DENIED_SESSION_MESSAGE_SEGMENT_CURSOR",
                {"message_id": message_id, "after_segment_number": after_segment_number},
                exit_code=2,
            )
        expected_previous_hash = str(predecessor[0])
    expected_number = after_segment_number + 1
    for segment in segments:
        if (
            segment["segment_number"] != expected_number
            or segment["previous_hash"] != expected_previous_hash
            or segment["text_sha256"] != hashlib.sha256(segment["text"].encode("utf-8")).hexdigest()
            or segment["content_hash"] != _segment_hash(segment)
        ):
            raise KaizenDenied(
                "DENIED_SESSION_MESSAGE_SEGMENT_CHAIN",
                {
                    "message_id": message_id,
                    "segment_number": segment["segment_number"],
                    "expected_segment_number": expected_number,
                },
                exit_code=2,
            )
        expected_number += 1
        expected_previous_hash = segment["content_hash"]
    if segments and segments[-1]["segment_number"] == message["segment_count"]:
        if segments[-1]["content_hash"] != message["last_segment_hash"]:
            raise KaizenDenied(
                "DENIED_SESSION_MESSAGE_SEGMENT_HEAD_MISMATCH",
                {"message_id": message_id},
                exit_code=2,
            )
    return {
        "status": "OK",
        "message": message,
        "segments": segments,
        "next_after_segment_number": segments[-1]["segment_number"] if segments else None,
    }


__all__ = [
    "append_session_message_text_conn",
    "create_session_message_conn",
    "finalize_session_message_conn",
    "read_session_message_segments_conn",
    "read_session_messages_conn",
]
