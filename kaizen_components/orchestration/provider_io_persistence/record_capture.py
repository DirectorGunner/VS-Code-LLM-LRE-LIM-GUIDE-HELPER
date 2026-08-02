"""Bounded top-level function fragments for kaizen_components.orchestration.provider_io_store."""

from __future__ import annotations

from ..provider_io_store_support import (
    KaizenDenied,
    _AGENT_EVENT_SELECT,
    _PROJECTION_PLACEHOLDER,
    _SELECT,
    _TEXT_KINDS,
    assert_redacted,
    db,
    hashlib,
    json,
    utc_text_hash,
)
def _deny(code: str, action: str, **details: Any) -> NoReturn:
    raise KaizenDenied(code, {**details, "required_action": action}, exit_code=2)
def _safe_projection_text(event: Mapping[str, Any], payload: bytes) -> str:
    del payload
    text = event.get("display_text")
    if not isinstance(text, str):
        text = _PROJECTION_PLACEHOLDER
    try:
        assert_redacted({"display_text": text})
    except KaizenDenied:
        return "[provider-visible content omitted from projection by redaction policy]"
    return text
def _event_payload(
    provider_io_id: str,
    event: Mapping[str, Any],
    payload: bytes,
    *,
    controller: str,
) -> tuple[str, str, str]:
    """Return semantic event_kind, summary, and safe JSON body."""

    capture_kind = str(event["capture_kind"])
    text = _safe_projection_text(event, payload)
    if controller == "observed" and capture_kind in _TEXT_KINDS:
        role = "user" if capture_kind == "user_prompt" else "assistant"
        body: dict[str, Any] = {"role": role, "text": text, "source": "observed"}
        if event.get("vendor_turn_id"):
            body["turn_id"] = event["vendor_turn_id"]
        return "chat_message", f"observed {role} message", json.dumps(body, ensure_ascii=True)
    body = {
        "provider_io_id": provider_io_id,
        "capture_kind": capture_kind,
        "visibility": event["visibility"],
        "provider_id": event["provider"],
        "transport_id": event["transport_id"],
        "display_text": text,
        "controller": controller,
    }
    if event.get("vendor_turn_id"):
        body["vendor_turn_id"] = event["vendor_turn_id"]
    if event.get("source_timestamp"):
        body["source_timestamp"] = event["source_timestamp"]
    return "provider_activity", f"{controller} provider {capture_kind}", json.dumps(body, ensure_ascii=True)
def _entry_event(entry: Mapping[str, Any]) -> dict[str, Any]:
    """Reconstruct the validated projection inputs retained beside the exact provider bytes."""

    return {
        "ingress_event_id": entry["ingress_event_id"],
        "transport_id": entry["transport_id"],
        "provider": entry["provider"],
        "vendor_session_root_id": entry["vendor_session_root_id"],
        "vendor_thread_id": entry["vendor_thread_id"],
        "vendor_turn_id": entry["vendor_turn_id"],
        "source_event_id": entry["source_event_id"],
        "source_sequence": entry["source_sequence"],
        "source_timestamp": entry["source_timestamp"],
        "capture_kind": entry["capture_kind"],
        "visibility": entry["visibility"],
        "display_text": entry["display_text"],
        "supersedes_provider_io_id": entry["supersedes_provider_io_id"],
    }
def _metadata_body(entry: Mapping[str, Any]) -> str:
    metadata = {
        "provider_io_id": entry["id"],
        "provider_id": entry["provider"],
        "transport_id": entry["transport_id"],
        "capture_kind": entry["capture_kind"],
        "visibility": entry["visibility"],
        "payload_sha256": entry["payload_sha256"],
        "payload_bytes": entry["payload_bytes"],
    }
    if entry["source_sequence"] is not None:
        metadata["source_sequence"] = entry["source_sequence"]
    if entry["source_timestamp"]:
        metadata["source_timestamp"] = entry["source_timestamp"]
    return json.dumps(metadata, ensure_ascii=True, sort_keys=True)
def _linked_event_violations(conn: Any, entry: Mapping[str, Any], payload: bytes) -> list[str]:
    """Return exact linkage/projection failures for one provider occurrence."""

    run = conn.execute(
        "SELECT r.session_id,s.controller FROM agent_runs r "
        "JOIN agent_sessions s ON s.id = r.session_id "
        "WHERE r.id = ? AND r.is_test = 0 AND s.is_test = 0",
        (entry["agent_run_id"],),
    ).fetchone()
    if run is None or run[0] != entry["session_id"] or run[1] not in ("driven", "observed"):
        return ["PROVIDER_IO_RUN_LINK"]
    controller = str(run[1])
    semantic_kind, semantic_summary, semantic_body = _event_payload(
        str(entry["id"]), _entry_event(entry), payload, controller=controller,
    )
    metadata_body = _metadata_body(entry)
    expected = {
        entry["created_event_id"]: {
            "id": entry["created_event_id"],
            "created_at": entry["created_at"],
            "agent_run_id": entry["agent_run_id"],
            "source_event_id": f"provider-io:{entry['ingress_event_id']}",
            "correlation_id": entry["vendor_turn_id"],
            "event_kind": "provider_io",
            "marker": "point",
            "code": entry["capture_kind"],
            "name": None,
            "status_message": None,
            "summary": f"captured provider {entry['capture_kind']}",
            "body": metadata_body,
            "content_hash": utc_text_hash({
                "id": entry["created_event_id"],
                "agent_run_id": entry["agent_run_id"],
                "event_kind": "provider_io",
                "body": metadata_body,
            }),
        },
        entry["projected_event_id"]: {
            "id": entry["projected_event_id"],
            "created_at": entry["created_at"],
            "agent_run_id": entry["agent_run_id"],
            "source_event_id": f"provider-projection:{entry['ingress_event_id']}",
            "correlation_id": entry["vendor_turn_id"],
            "event_kind": semantic_kind,
            "marker": "point",
            "code": entry["capture_kind"],
            "name": None,
            "status_message": None,
            "summary": semantic_summary,
            "body": semantic_body,
            "content_hash": utc_text_hash({
                "id": entry["projected_event_id"],
                "agent_run_id": entry["agent_run_id"],
                "event_kind": semantic_kind,
                "body": semantic_body,
            }),
        },
    }
    rows = conn.execute(
        f"SELECT {_AGENT_EVENT_SELECT} FROM agent_events WHERE id IN (?,?) AND EXISTS ("
        "SELECT 1 FROM agent_runs r WHERE r.id = agent_events.agent_run_id AND r.is_test = 0)",
        (entry["created_event_id"], entry["projected_event_id"]),
    ).fetchall()
    fields = _AGENT_EVENT_SELECT.split(",")
    actual = {row[0]: dict(zip(fields, row, strict=True)) for row in rows}
    violations: list[str] = []
    for event_id, code in (
        (entry["created_event_id"], "PROVIDER_IO_CREATED_EVENT"),
        (entry["projected_event_id"], "PROVIDER_IO_PROJECTED_EVENT"),
    ):
        row = actual.get(event_id)
        if row is None or any(row[field] != value for field, value in expected[event_id].items()):
            violations.append(code)
    created = actual.get(entry["created_event_id"])
    projected = actual.get(entry["projected_event_id"])
    if created is not None and projected is not None \
            and projected["sequence_no"] != created["sequence_no"] + 1:
        violations.append("PROVIDER_IO_EVENT_SEQUENCE")
    return violations
def _row_dict(row: tuple[Any, ...]) -> dict[str, Any]:
    return dict(zip(_SELECT.split(","), row, strict=True))
def _ack(entry: Mapping[str, Any], *, deduplicated: bool) -> dict[str, Any]:
    return {
        "status": "OK",
        "type": "provider_io_ack",
        "provider_io_id": entry["id"],
        "session_id": entry["session_id"],
        "agent_run_id": entry["agent_run_id"],
        "created_event_id": entry["created_event_id"],
        "projected_event_id": entry["projected_event_id"],
        "payload_sha256": entry["payload_sha256"],
        "payload_bytes": entry["payload_bytes"],
        "deduplicated": deduplicated,
    }
def _pair_ack(
    occurrence: Mapping[str, Any],
    gap: Mapping[str, Any],
    *,
    pair_id: str,
    deduplicated: bool,
) -> dict[str, Any]:
    if occurrence["session_id"] != gap["session_id"] \
            or occurrence["agent_run_id"] != gap["agent_run_id"]:
        _deny(
            "DENIED_PROVIDER_IO_PAIR_IDENTITY",
            "one hook pair must resolve to the same durable session and run",
        )
    return {
        "status": "OK",
        "type": "provider_io_pair_ack",
        "pair_id": pair_id,
        "session_id": occurrence["session_id"],
        "agent_run_id": occurrence["agent_run_id"],
        "occurrence": _ack(occurrence, deduplicated=deduplicated),
        "gap": _ack(gap, deduplicated=deduplicated),
        "deduplicated": deduplicated,
    }
def _existing_rows(conn: Any, event: Mapping[str, Any]) -> list[dict[str, Any]]:
    rows: list[tuple[Any, ...]] = []
    ingress = conn.execute(
        f"SELECT {_SELECT} FROM provider_io_entries WHERE ingress_event_id = ? "
        "AND EXISTS (SELECT 1 FROM agent_runs r "
        "WHERE r.id = provider_io_entries.agent_run_id AND r.is_test = 0)",
        (event["ingress_event_id"],),
    ).fetchone()
    if ingress is not None:
        rows.append(ingress)
    if event.get("source_event_id"):
        source = conn.execute(
            f"SELECT {_SELECT} FROM provider_io_entries WHERE transport_id = ? "
            "AND vendor_session_root_id = ? AND source_event_id = ? "
            "AND EXISTS (SELECT 1 FROM agent_runs r "
            "WHERE r.id = provider_io_entries.agent_run_id AND r.is_test = 0)",
            (event["transport_id"], event["vendor_session_root_id"], event["source_event_id"]),
        ).fetchone()
        if source is not None and (not rows or source[0] != rows[0][0]):
            rows.append(source)
    return [_row_dict(row) for row in rows]
def _replay_matches(
    conn: Any,
    entry: Mapping[str, Any],
    event: Mapping[str, Any],
    *,
    payload_sha256: str,
    payload_bytes: int,
    payload: bytes | None,
) -> bool:
    fields = (
        "transport_id", "provider", "vendor_session_root_id", "vendor_thread_id", "vendor_turn_id",
        "source_event_id", "source_sequence", "source_timestamp", "capture_kind", "visibility",
        "supersedes_provider_io_id",
    )
    if any(entry[field] != event.get(field) for field in fields):
        return False
    if entry["payload_format"] != "provider-event-bytes-v1" \
            or entry["payload_sha256"] != payload_sha256 or entry["payload_bytes"] != payload_bytes:
        return False
    stored_payload = bytes(entry["payload"])
    if len(stored_payload) != entry["payload_bytes"] \
            or hashlib.sha256(stored_payload).hexdigest() != entry["payload_sha256"]:
        return False
    if payload is not None and stored_payload != payload:
        return False
    if entry["display_text"] != _safe_projection_text(event, stored_payload):
        return False
    return not _linked_event_violations(conn, entry, stored_payload)
def _record_in_tx(
    conn: Any,
    event: Mapping[str, Any],
    payload: bytes,
    *,
    session_id: str,
    agent_run_id: str,
    provider_io_id: str,
    created_event_id: str,
    projected_event_id: str,
    created_at: str,
) -> dict[str, Any]:
    payload_sha256 = hashlib.sha256(payload).hexdigest()
    payload_bytes = len(payload)
    display_text = _safe_projection_text(event, payload)
    projection_event = {**dict(event), "display_text": display_text}
    run = conn.execute(
        "SELECT r.session_id,s.controller FROM agent_runs r "
        "JOIN agent_sessions s ON s.id = r.session_id "
        "WHERE r.id = ? AND r.is_test = 0 AND s.is_test = 0",
        (agent_run_id,),
    ).fetchone()
    if run is None or run[0] != session_id:
        _deny(
            "DENIED_PROVIDER_IO_RUN",
            "capture into one existing observed run linked to the supplied session",
            session_id=session_id, agent_run_id=agent_run_id,
        )
    if run[1] not in ("driven", "observed"):
        _deny(
            "DENIED_PROVIDER_IO_RUN",
            "capture into one driven or observed conversation run",
            session_id=session_id, agent_run_id=agent_run_id,
        )
    semantic_kind, semantic_summary, semantic_body = _event_payload(
        provider_io_id, projection_event, payload, controller=str(run[1]),
    )
    rows = _existing_rows(conn, event)
    if rows:
        if len(rows) != 1 or not _replay_matches(
            conn, rows[0], event,
            payload_sha256=payload_sha256, payload_bytes=payload_bytes, payload=payload,
        ):
            _deny(
                "DENIED_PROVIDER_IO_REPLAY_MISMATCH",
                "reuse an ingress/source event id only for the exact original provider occurrence",
            )
        return _ack(rows[0], deduplicated=True)
    supersedes = event.get("supersedes_provider_io_id")
    if supersedes:
        prior = conn.execute(
            "SELECT session_id FROM provider_io_entries WHERE id = ? "
            "AND EXISTS (SELECT 1 FROM agent_runs r "
            "WHERE r.id = provider_io_entries.agent_run_id AND r.is_test = 0)",
            (supersedes,),
        ).fetchone()
        if prior is None or prior[0] != session_id:
            _deny(
                "DENIED_PROVIDER_IO_SUPERSEDES",
                "supersedes_provider_io_id must name an entry in the same session",
            )
    metadata = {
        "provider_io_id": provider_io_id,
        "provider_id": event["provider"],
        "transport_id": event["transport_id"],
        "capture_kind": event["capture_kind"],
        "visibility": event["visibility"],
        "payload_sha256": payload_sha256,
        "payload_bytes": payload_bytes,
    }
    if event.get("source_sequence") is not None:
        metadata["source_sequence"] = event["source_sequence"]
    if event.get("source_timestamp"):
        metadata["source_timestamp"] = event["source_timestamp"]
    metadata_body = json.dumps(metadata, ensure_ascii=True, sort_keys=True)
    metadata_sequence = db.allocate_agent_event_sequence(conn, agent_run_id)
    metadata_hash = utc_text_hash({
        "id": created_event_id, "agent_run_id": agent_run_id,
        "event_kind": "provider_io", "body": metadata_body,
    })
    conn.execute(
        "INSERT INTO agent_events "
        "(id,created_at,agent_run_id,sequence_no,source_event_id,correlation_id,event_kind,"
        "marker,code,name,status_message,summary,body,content_hash) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            created_event_id, created_at, agent_run_id, metadata_sequence,
            f"provider-io:{event['ingress_event_id']}", event.get("vendor_turn_id"),
            "provider_io", "point", event["capture_kind"], None, None,
            f"captured provider {event['capture_kind']}", metadata_body, metadata_hash,
        ),
    )
    projected_sequence = db.allocate_agent_event_sequence(conn, agent_run_id)
    projected_hash = utc_text_hash({
        "id": projected_event_id, "agent_run_id": agent_run_id,
        "event_kind": semantic_kind, "body": semantic_body,
    })
    conn.execute(
        "INSERT INTO agent_events "
        "(id,created_at,agent_run_id,sequence_no,source_event_id,correlation_id,event_kind,"
        "marker,code,name,status_message,summary,body,content_hash) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            projected_event_id, created_at, agent_run_id, projected_sequence,
            f"provider-projection:{event['ingress_event_id']}", event.get("vendor_turn_id"),
            semantic_kind, "point", event["capture_kind"], None, None,
            semantic_summary, semantic_body, projected_hash,
        ),
    )
    conn.execute(
        "INSERT INTO provider_io_entries "
        "(id,created_at,session_id,agent_run_id,created_event_id,projected_event_id,"
        "ingress_event_id,transport_id,provider,vendor_session_root_id,vendor_thread_id,"
        "vendor_turn_id,source_event_id,source_sequence,source_timestamp,capture_kind,"
        "visibility,display_text,supersedes_provider_io_id,payload_format,payload,payload_sha256,payload_bytes) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            provider_io_id, created_at, session_id, agent_run_id, created_event_id,
            projected_event_id, event["ingress_event_id"], event["transport_id"],
            event["provider"], event["vendor_session_root_id"], event.get("vendor_thread_id"),
            event.get("vendor_turn_id"), event.get("source_event_id"),
            event.get("source_sequence"), event.get("source_timestamp"),
            event["capture_kind"], event["visibility"], display_text,
            event.get("supersedes_provider_io_id"), "provider-event-bytes-v1", payload,
            payload_sha256, payload_bytes,
        ),
    )
    return _ack({
        "id": provider_io_id, "session_id": session_id, "agent_run_id": agent_run_id,
        "created_event_id": created_event_id, "projected_event_id": projected_event_id,
        "payload_sha256": payload_sha256, "payload_bytes": payload_bytes,
    }, deduplicated=False)
