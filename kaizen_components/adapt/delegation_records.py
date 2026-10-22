"""Persist specification-bound requests and transactionally paired delegation results."""

from __future__ import annotations

import json
from typing import Any

from kaizen_components import db
from kaizen_components.delegation_hashes import packet_hash
from kaizen_components.delegation_conversion import historical_evidence
from kaizen_components.adapt.delegation_payload import assemble_body
from kaizen_components.adapt.delegation_payload import canonical
from kaizen_components.adapt.delegation_payload import generated_payload
from kaizen_components.adapt.delegation_payload import packet_input
from kaizen_components.adapt.delegation_payload import validate_body
from kaizen_components.delegation_reads import PACKET_COLUMNS, packet_row
from kaizen_components.delegation_sources import capture_sources
from kaizen_components.denials import KaizenDenied
from kaizen_components.delegation_text import message
from kaizen_components.planning_support import required_id


def _insert(conn: Any, row: dict[str, Any]) -> dict[str, Any]:
    row["content_hash"] = packet_hash(row)
    conn.execute(
        "INSERT INTO subagent_packets (" + ",".join(PACKET_COLUMNS) + ") VALUES (" +
        ",".join("?" for _ in PACKET_COLUMNS) + ")", tuple(row[name] for name in PACKET_COLUMNS),
    )
    return {"status": "OK", "id": row["id"], "target_id": row["target_id"],
            "content_hash": row["content_hash"], **({"request_id": row["request_id"]} if row["request_id"] else {})}


def prepare_packet(anchor: str, payload: dict[str, Any]) -> dict[str, Any]:
    anchor = required_id({"id": anchor}, "id")
    fields = packet_input(payload, preparing=True)

    def snapshot(conn: Any) -> dict[str, Any]:
        conn.execute("BEGIN")
        try:
            return capture_sources(conn, anchor, fields.get("task_ids"))
        finally:
            conn.execute("ROLLBACK")

    selected = db.read_retry(snapshot)
    selected_bytes = canonical(selected)
    body = assemble_body(fields["body"], selected)
    validate_body(body)
    row = {
        "id": db.new_id("sp"), "created_at": db.now(), "packet_type": "request",
        "target_id": anchor, "request_id": None, "title": fields["title"], "summary": fields["summary"],
        "body": body, "payload_json": canonical({"metadata": fields["metadata"], "delegation": generated_payload(selected)}),
    }

    def operation(conn: Any, _attempt: int) -> dict[str, Any]:
        current = capture_sources(conn, anchor, fields.get("task_ids"))
        if canonical(current) != selected_bytes:
            raise KaizenDenied("DENIED_DELEGATION_SOURCE_CHANGED", {
                "id": anchor,
                "required_action": message("changed_selection"),
            }, exit_code=2)
        validate_body(body)
        return _insert(conn, row)

    return db.write_tx(operation)


def accept_packet(anchor: str, payload: dict[str, Any]) -> dict[str, Any]:
    anchor = required_id({"id": anchor}, "id")
    fields = packet_input(payload, preparing=False)
    validate_body(fields["body"])
    record_id, created_at = db.new_id("sp"), db.now()

    def operation(conn: Any, _attempt: int) -> dict[str, Any]:
        request = packet_row(conn, anchor)
        if request["packet_type"] != "request":
            raise KaizenDenied("DENIED_DELEGATION_REQUEST_REQUIRED", {
                "id": anchor, "required_action": message("request_anchor"),
            }, exit_code=2)
        if packet_hash(request) != request["content_hash"]:
            raise KaizenDenied("DENIED_DELEGATION_HASH_MISMATCH", {
                "id": anchor, "required_action": message("request_hash"),
            }, exit_code=2)
        historical = historical_evidence(conn, anchor)
        try:
            source = json.loads(request["payload_json"])
        except (TypeError, ValueError) as error:
            raise KaizenDenied("DENIED_DELEGATION_PAYLOAD_INTEGRITY", {
                "id": anchor, "required_action": message("request_payload"),
            }, exit_code=2) from error
        if not isinstance(source, dict):
            raise KaizenDenied("DENIED_DELEGATION_PAYLOAD_INTEGRITY", {
                "id": anchor, "required_action": message("request_object"),
            }, exit_code=2)
        generated = {} if historical else source.get("delegation", {})
        if not isinstance(generated, dict):
            raise KaizenDenied("DENIED_DELEGATION_PAYLOAD_INTEGRITY", {
                "id": anchor, "required_action": message("request_generated"),
            }, exit_code=2)
        validate_body(fields["body"])
        return _insert(conn, {
            "id": record_id, "created_at": created_at, "packet_type": "ingest",
            "target_id": request["target_id"], "request_id": anchor,
            "title": fields["title"], "summary": fields["summary"], "body": fields["body"],
            "payload_json": canonical({"metadata": fields["metadata"], "delegation": generated}),
        })

    return db.write_tx(operation)
