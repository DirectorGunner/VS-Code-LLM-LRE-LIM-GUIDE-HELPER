"""Immutable exact source payloads accessed only through managed record interfaces."""

from kaizen_components import message_display as display
from kaizen_components.denial_display import attach_denial

import json
from typing import NoReturn

from ..db import read_retry
from ..denials import KaizenDenied
from .authored_hashes import canonical_bytes, envelope_sha256


def archive_denial(reason) -> NoReturn:
    action = display.text('core.manage.source_workflow.archive.action')
    raise attach_denial(KaizenDenied("DENIED_RULE_SOURCE_ARCHIVE", {
        "reason": reason.canonical if isinstance(reason, display.Message) else reason,
        "required_action": action.canonical}, exit_code=2), reason=reason, required_action=action)


def read_archive(conn, identity):
    row = conn.execute("SELECT request_id,kind,payload_json,payload_sha256,created_at FROM doctrine_source_archive WHERE id=?",
                        (identity,)).fetchone()
    if row is None:
        archive_denial(display.text('core.manage.source_workflow.archive.missing'))
    payload = json.loads(row[2])
    if envelope_sha256(payload) != row[3]:
        archive_denial(display.text('core.manage.source_workflow.archive.checksum'))
    return {"id": identity, "request_id": row[0], "kind": row[1], "payload": payload,
            "payload_sha256": row[3], "created_at": row[4]}


def save_archive(conn, *, request_id, kind, payload, created_at):
    checksum = envelope_sha256(payload)
    existing = conn.execute("SELECT id FROM doctrine_source_archive WHERE request_id=?", (request_id,)).fetchone()
    if existing:
        record = read_archive(conn, existing[0])
        if record["payload_sha256"] != checksum or record["kind"] != kind:
            archive_denial(display.text('core.manage.source_workflow.archive.replay'))
        return record
    identity = "source_archive_" + envelope_sha256({"request_id": request_id, "kind": kind, "payload_sha256": checksum})
    conn.execute("INSERT INTO doctrine_source_archive VALUES (?,?,?,?,?,?)", (
        identity, request_id, kind, canonical_bytes(payload).decode(), checksum, created_at))
    return read_archive(conn, identity)


def return_archive(identity, *, scope="machine", noun="rules", namespace_id=None):
    def operation(conn):
        record = read_archive(conn, identity)
        if record["kind"] == "source_migration":
            if scope != "project" or record["payload"]["namespace_id"] != namespace_id or record["payload"]["noun"] != noun:
                archive_denial(display.text('core.manage.source_workflow.archive.namespace'))
        elif scope != "machine" or noun != "rules":
            archive_denial(display.text('core.manage.source_workflow.archive.scope'))
        return {"status": "OK", "archive": record}

    return read_retry(operation)
