"""Admit exact portable source snapshots with truthful imported provenance and no file writes."""

from kaizen_components import message_display as display
from kaizen_components.denial_display import attach_denial

import hashlib
import re
from typing import NoReturn

from ..db import now, write_tx
from ..denials import KaizenDenied
from .authored_hashes import canonical_bytes, envelope_sha256
from .document_metadata import directives, markdown_tokens
from .item_drafts import _references
from .item_metadata import validate_item_metadata
from .item_store import read_revision
from .integrity_manifest import manifest_path
from .portable_discovery import discover_sources
from .portable_metadata import document_targets
from .publication_archive import capture_outputs
from .publication_journal import advance_publication, begin_publication, publication, recorded_publication
from .published_generation import read_generation, snapshot_heads

ACTION = "import verified published sources into a new namespace; preserve changed existing items as individual sync drafts"


_OWNED_ACTION = ACTION


def _action():
    if ACTION is not _OWNED_ACTION:
        return ACTION
    return display.text('core.manage.generation_messages.import.action')


def _deny(reason, **fields) -> NoReturn:
    action = display.text('core.manage.generation_messages.import.collision_action') if fields.get("collision_kind") in (
        "unresolved_entity_identity", "document_identity") else _action()
    raise attach_denial(KaizenDenied('DENIED_RULE_PUBLISHED_IMPORT', {
        "reason": reason.canonical if isinstance(reason, display.Message) else reason,
        **fields,
        "required_action": action.canonical if isinstance(action, display.Message) else action,
    }, exit_code=2), reason=reason, required_action=action)


def source_framing(document, config):
    if document.path in config.adapters or document.metadata["kind"] == "design-reference":
        return [{"text": document.raw.decode("utf-8")}]
    offsets = [0] + [match.end() for match in re.finditer(rb"\r\n|\r|\n", document.raw)] + [len(document.raw)]
    markers = [(offsets[span[0]], offsets[span[1]]) for name, _, span in
               directives(markdown_tokens(document.raw.decode(), document.path), document.path) if name == "document"]
    if len(markers) != 1:
        _deny(display.text('core.manage.generation_messages.import.marker'))
    slots = [(*markers[0], {"document_metadata": True})]
    slots.extend((*packet.packet_span, {"entity_id": packet.entity_id}) for packet in document.packets)
    parts, cursor = [], 0
    for start, end, slot in sorted(slots, key=lambda value: value[0]):
        if start < cursor:
            _deny(display.text('core.manage.generation_messages.import.overlap'))
        if start > cursor:
            parts.append({"text": document.raw[cursor:start].decode()})
        parts.append(slot)
        cursor = end
    if cursor < len(document.raw):
        parts.append({"text": document.raw[cursor:].decode()})
    return parts


def _insert_item(conn, document, packet, config, stamp, *, provenance=None):
    fields = packet.fields
    validate_item_metadata(packet.kind, fields["metadata"], scope=config.scope, targets=document_targets(document.metadata))
    conn.execute("INSERT INTO doctrine_revision VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", (
        packet.revision_id, packet.entity_id, 1, packet.body, fields["term"], canonical_bytes(fields["metadata"]).decode(),
        canonical_bytes(fields["placement"]).decode(), fields["body_sha256"], fields["revision_sha256"], None, None, stamp))
    conn.execute("INSERT INTO doctrine_import_origin VALUES (?,?,?,?,?,?)", (packet.revision_id, document.path, document.sha256,
        canonical_bytes(fields["predecessor"]).decode(), canonical_bytes(provenance if provenance is not None else {
            "kind": "published_source_import", "owner_review": "unknown", "body_span": list(packet.body_span)}).decode(), stamp))
    read_revision(conn, packet.revision_id)


def _insert_document(conn, document, config, stamp):
    identity = document.metadata["document_id"]
    framing = source_framing(document, config)
    members = [{"entity_id": packet.entity_id, "revision_id": packet.revision_id,
                "revision_sha256": packet.fields["revision_sha256"]} for packet in document.packets]
    checksum = envelope_sha256({"document_id": identity, "path": document.path, "metadata": document.metadata,
        "framing": framing, "members": members, "file_sha256": document.sha256, "predecessor": None})
    revision_id = "document_revision_" + checksum
    conn.execute("INSERT INTO doctrine_document (id,namespace_id,audience,kind,created_at) VALUES (?,?,?,?,?)",
                 (identity, config.namespace_id, config.scope, document.metadata["kind"], stamp))
    conn.execute("INSERT INTO doctrine_document_revision VALUES (?,?,?,?,?,?,?,?,?,?,?)", (
        revision_id, identity, 1, document.path, canonical_bytes(document.metadata).decode(), canonical_bytes(framing).decode(),
        document.sha256, checksum, None, None, stamp))
    for index, packet in enumerate(document.packets, 1):
        conn.execute("INSERT INTO doctrine_membership VALUES (?,?,?,?)", (revision_id, index, packet.entity_id, packet.revision_id))
    conn.execute("UPDATE doctrine_document SET published_revision_id=? WHERE id=?", (revision_id, identity))


def import_published_sources(*, request_id, root, config, noun):
    from .publication_engine import _configuration_hash, _machine_identity, _summary

    if not isinstance(request_id, str) or not request_id.strip() or noun not in ("rules", "definitions"):
        _deny(display.text('core.manage.generation_messages.import.request'))
    kinds = ("rules", "design-reference") if noun == "rules" else ("definitions",)
    documents = tuple(document for document in discover_sources(root, config) if document.metadata["kind"] in kinds)
    if not documents:
        _deny(display.text('core.manage.generation_messages.import.sources'))
    _machine_identity(config, [{"operation": {"metadata": document.metadata}} for document in documents])
    manifest_file = root / manifest_path(config)
    portable_files = {document.path: document.raw for document in documents}
    if manifest_file.is_file():
        portable_files[manifest_path(config)] = manifest_file.read_bytes()
    fingerprint = envelope_sha256({"sources": {path: hashlib.sha256(raw).hexdigest() for path, raw in portable_files.items()},
                                   "noun": noun, "configuration_sha256": _configuration_hash(config)})

    def operation(conn, _attempt):
        previous = publication(conn, request_id)
        if previous:
            if previous["request"].get("input_sha256") != fingerprint or previous["state"] != "completed":
                _deny(display.text('core.manage.generation_messages.import.replay'))
            return _summary(previous)
        for (identity,) in conn.execute("SELECT request_id FROM doctrine_publication WHERE namespace_id=?", (config.namespace_id,)):
            if recorded_publication(conn, identity)["state"] not in ("completed", "aborted"):
                _deny(display.text('core.manage.generation_messages.import.pending'), request_id=identity)
        stamp = now()
        for document in documents:
            existing_document = conn.execute("SELECT r.file_sha256 FROM doctrine_document d LEFT JOIN doctrine_document_revision r "
                "ON r.id=d.published_revision_id WHERE d.id=?", (document.metadata["document_id"],)).fetchone()
            if existing_document:
                _deny(display.text('core.manage.generation_messages.import.document'), path=document.path,
                      collision_kind="same_document_snapshot" if existing_document[0] == document.sha256 else "document_identity",
                      document_id=document.metadata["document_id"], source_sha256=document.sha256)
            for packet in document.packets:
                existing = conn.execute("SELECT published_revision_id,draft_revision_id FROM doctrine_entity WHERE id=?",
                                        (packet.entity_id,)).fetchone()
                if existing:
                    head = existing[0] or existing[1]
                    previous = packet.fields["predecessor"]
                    collision = "same_revision" if packet.revision_id in existing else \
                        "linked_revision" if previous and previous["revision_id"] == head else "unresolved_entity_identity"
                    _deny(display.text('core.manage.generation_messages.import.entity'), entity_id=packet.entity_id,
                          collision_kind=collision, existing_revision_id=head, source_revision_id=packet.revision_id)
                conn.execute("INSERT INTO doctrine_entity (id,namespace_id,audience,kind,created_at) VALUES (?,?,?,?,?)",
                             (packet.entity_id, config.namespace_id, config.scope, packet.kind, stamp))
        for document in documents:
            for packet in document.packets:
                _insert_item(conn, document, packet, config, stamp)
        for document in documents:
            for packet in document.packets:
                _references(conn, packet.revision_id, packet.fields["metadata"].get("references", []), config.namespace_id, config.scope)
                conn.execute("UPDATE doctrine_entity SET published_revision_id=? WHERE id=?", (packet.revision_id, packet.entity_id))
            _insert_document(conn, document, config, stamp)
        files = portable_files
        outputs = [{"path": path, "before_sha256": hashlib.sha256(raw).hexdigest(),
                    "after_sha256": hashlib.sha256(raw).hexdigest()} for path, raw in files.items()]
        metadata = {document.path: document.metadata for document in documents}
        metadata.setdefault(manifest_path(config), {"edit_ownership": "model"})
        request = {"selected_revisions": [], "authorization": [], "expected_heads": {}, "authorized_documents": [],
            "operations": [], "scope": config.scope, "noun": noun, "provenance": {"kind": "published_source_import", "owner_review": "unknown"},
            "outputs": capture_outputs(root, outputs, files, metadata),
            "input_sha256": fingerprint, "configuration_sha256": _configuration_hash(config)}
        record = begin_publication(conn, request_id=request_id, namespace_id=config.namespace_id, request=request, created_at=stamp)
        for state in ("staged", "promoting", "completed"):
            details = snapshot_heads(conn, config.namespace_id, config.scope) if state == "completed" else {"files_written": False}
            record = advance_publication(conn, request_id=request_id, expected_event_sha256=record["event_sha256"],
                                         state=state, details=details, created_at=now())
        read_generation(conn, namespace_id=config.namespace_id, scope=config.scope)
        return _summary(record) | {"provenance": request["provenance"]}

    return write_tx(operation)
