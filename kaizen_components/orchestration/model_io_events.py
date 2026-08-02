"""Exact model-I/O event-envelope persistence helpers."""

from __future__ import annotations

import json
from typing import Any

from ..denials import KaizenDenied
from ..hashing import utc_text_hash
from ..schemas import validate_record
from ..schemas.validator import validate_model_io_event_body
from .model_io_protocol import event_source


def _deny(code: str, field: str, reason: str) -> None:
    """Raise a model-I/O denial without including exact payload content."""

    raise KaizenDenied(
        code,
        {"field": field, "reason": reason, "required_action": "reject the boundary without provider delivery"},
        exit_code=2,
    )


def build_event_body(**fields: Any) -> dict[str, Any]:
    """Build and validate the exact safe event body for one occurrence state."""

    conditional = fields.pop("conditional")
    return validate_model_io_event_body({**fields, **conditional})


def load_creation_body(conn: Any, entry: dict[str, Any]) -> dict[str, Any]:
    """Load and strictly validate an occurrence's authoritative creation event body."""

    row = conn.execute(
        "SELECT agent_run_id,correlation_id,event_kind,marker,source_event_id,created_at,body "
        "FROM agent_events WHERE id = ? AND EXISTS (SELECT 1 FROM agent_runs r "
        "WHERE r.id = agent_events.agent_run_id AND r.is_test = 0)",
        (entry["created_event_id"],),
    ).fetchone()
    identity = (entry["agent_run_id"], entry["id"], "model_io", "point")
    if row is None or row[:4] != identity or row[4] != event_source("create", entry["agent_run_id"], entry["source_event_id"]) or row[5] != entry["created_at"]:
        _deny("DENIED_MODEL_IO_REPLAY_MISMATCH", "created_event_id", "creation event identity changed")
    return validate_model_io_event_body(row[6])


def validate_exact_replay(conn: Any, entry: dict[str, Any], **expected: Any) -> None:
    """Accept only a byte- and metadata-identical occurrence retry for one deterministic source ID."""

    conditional = expected.pop("conditional")
    initial_state = expected.pop("initial_state")
    actual = {key: entry[key] for key in expected}
    if actual != expected or bytes(entry["payload"]) != expected["payload"]:
        _deny("DENIED_MODEL_IO_REPLAY_MISMATCH", "source_event_id", "occurrence retry bytes or metadata changed")
    creation = load_creation_body(conn, entry)
    expected_body = build_event_body(
        model_io_id=entry["id"],
        direction=entry["direction"],
        boundary_kind=entry["boundary_kind"],
        payload_bytes=entry["payload_bytes"],
        payload_sha256=entry["payload_sha256"],
        previous_delivery_state=None,
        delivery_state=initial_state,
        conditional=conditional,
    )
    if creation != expected_body:
        _deny("DENIED_MODEL_IO_REPLAY_MISMATCH", "created_event_id", "creation event metadata changed")


def append_event(
    conn: Any,
    *,
    event_id: str,
    created_at: str,
    agent_run_id: str,
    source_event_id: str,
    model_io_id: str,
    body: dict[str, Any],
) -> None:
    """Append one validated gapless model_io:point event on the caller's open transaction."""

    body_json = json.dumps(body, sort_keys=True, separators=(",", ":"))
    summary = f"Model I/O {body['direction']} {body['boundary_kind']} {body['delivery_state']}."
    clean = {
        "source_event_id": source_event_id,
        "correlation_id": model_io_id,
        "event_kind": "model_io",
        "marker": "point",
        "summary": summary,
        "body": body_json,
    }
    validate_record("agent_event", clean)
    existing = conn.execute(
        "SELECT id,correlation_id,body FROM agent_events "
        "WHERE agent_run_id = ? AND source_event_id = ? "
        "AND EXISTS (SELECT 1 FROM agent_runs r "
        "WHERE r.id = agent_events.agent_run_id AND r.is_test = 0)",
        (agent_run_id, source_event_id),
    ).fetchone()
    if existing is not None:
        if existing[1] == model_io_id and validate_model_io_event_body(existing[2]) == body:
            return
        _deny("DENIED_MODEL_IO_REPLAY_MISMATCH", "source_event_id", "agent event retry metadata changed")
    updated = conn.execute(
        "UPDATE agent_runs SET session_id = session_id WHERE id = ? AND is_test = 0",
        (agent_run_id,),
    )
    if getattr(updated, "rowcount", 1) != 1:
        _deny("DENIED_MODEL_IO_REFERENCE", "agent_run_id", "run disappeared before event allocation")
    sequence_no = int(conn.execute(
        "SELECT COALESCE(MAX(sequence_no), 0) FROM agent_events WHERE agent_run_id = ? "
        "AND EXISTS (SELECT 1 FROM agent_runs r "
        "WHERE r.id = agent_events.agent_run_id AND r.is_test = 0)",
        (agent_run_id,),
    ).fetchone()[0]) + 1
    content_hash = utc_text_hash({"id": event_id, "agent_run_id": agent_run_id, **clean})
    conn.execute(
        "INSERT INTO agent_events "
        "(id,created_at,agent_run_id,sequence_no,source_event_id,correlation_id,event_kind,marker,"
        "code,name,status_message,summary,body,content_hash) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            event_id, created_at, agent_run_id, sequence_no, source_event_id, model_io_id,
            "model_io", "point", None, None, None, summary, body_json, content_hash,
        ),
    )
