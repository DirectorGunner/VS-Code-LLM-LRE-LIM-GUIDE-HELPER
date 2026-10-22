"""Retain exact supplied HTML before its Scope-authorized design operation executes."""

from kaizen_components import message_display as display
from kaizen_components.denial_display import attach_denial

import hashlib
from typing import NoReturn

from ..db import now, write_tx
from ..denials import KaizenDenied
from ..paths import relative_posix
from .authored_hashes import envelope_sha256
from .document_metadata import document_metadata
from .portable_metadata import validate_document_metadata


def _integrity_denial(code, fields, *, exit_code):
    action = fields["required_action"]
    canonical = action.canonical if isinstance(action, display.Message) else action
    return attach_denial(KaizenDenied(code, {**fields, "required_action": canonical}, exit_code=exit_code),
                         required_action=action)


def archive_design(source_path, *, request_id, application, config, root):
    def deny() -> NoReturn:
        raise _integrity_denial("DENIED_RULE_DESIGN_SYNC", {
            "required_action": display.text('core.manage.integrity_messages.design.source')}, exit_code=2)

    source = relative_posix(root, source_path)
    raw = source_path.read_bytes()
    try:
        text = raw.decode("utf-8")
        declared = document_metadata(text, source)
        if declared is None:
            deny()
        metadata = validate_document_metadata(declared, source)
    except (UnicodeDecodeError, TypeError):
        deny()
    if metadata["kind"] != "design-reference" or config.scope != "project" or type(application) is not dict:
        deny()
    operations = application.get("documents")
    if type(operations) is not list or len(operations) != 1 or type(operations[0]) is not dict:
        deny()
    operation = operations[0].get("operation", {})
    if operation.get("content") != text or operation.get("metadata") != metadata:
        deny()
    checksum = hashlib.sha256(raw).hexdigest()
    fingerprint = envelope_sha256({"source_path": source, "source_sha256": checksum, "application": application})

    def write(conn, _attempt):
        previous = conn.execute("SELECT request_sha256 FROM doctrine_sync_source WHERE request_id=?", (request_id,)).fetchone()
        if previous:
            if previous != (fingerprint,):
                deny()
        else:
            conn.execute("INSERT INTO doctrine_sync_source VALUES (?,?,?,?,?,?,?,?,?)", (
                request_id, config.namespace_id, config.scope, "rule", source, raw, checksum, fingerprint, now()))
        return {"source_sha256": checksum, "sync_request_id": request_id}

    return write_tx(write)
