"""Preserve raw sources and prepare item drafts and container candidates without publication."""

from kaizen_components import message_display as display

import base64
import hashlib

from ..db import now, write_tx
from .authored_hashes import envelope_sha256
from .item_drafts import _references
from .item_references import verify_reference_graph
from .item_store import read_revision
from .published_import import _insert_item
from .source_archives import archive_denial, read_archive, save_archive
from .source_configuration import confined_path
from .source_migration_read import read_migration_sources
from .source_migration_render import render_source_candidate
from .integrity_manifest import item_entry


def prepare_source_migration(*, request_id, declarations, root, config, noun):
    if not isinstance(request_id, str) or not request_id.strip() or config.scope != "project":
        archive_denial(display.text('core.manage.source_workflow.migration.request'))
    documents, origins, findings = read_migration_sources(declarations, root=root, config=config, noun=noun)
    fingerprint = envelope_sha256({"declarations": declarations, "namespace_id": config.namespace_id, "noun": noun})

    def operation(conn, _attempt):
        previous = conn.execute("SELECT id FROM doctrine_source_archive WHERE request_id=?", (request_id,)).fetchone()
        if previous:
            saved = read_archive(conn, previous[0])
            if saved["kind"] != "source_migration" or saved["payload"]["input_sha256"] != fingerprint:
                archive_denial(display.text('core.manage.source_workflow.migration.replay'))
            return {"status": "OK", "archive_id": saved["id"], "payload_sha256": saved["payload_sha256"], "replayed": True}
        stamp = now()
        for document in documents:
            for packet in document.packets:
                if conn.execute("SELECT 1 FROM doctrine_entity WHERE id=?", (packet.entity_id,)).fetchone():
                    archive_denial(display.text('core.manage.source_workflow.migration.identity'))
                conn.execute("INSERT INTO doctrine_entity (id,namespace_id,audience,kind,created_at) VALUES (?,?,?,?,?)",
                             (packet.entity_id, config.namespace_id, config.scope, packet.kind, stamp))
        for document in documents:
            for packet in document.packets:
                _insert_item(conn, document, packet, config, stamp, provenance={
                    "kind": "raw_source_migration", "owner_review": "unknown", **origins[packet.entity_id]})
        for document in documents:
            for packet in document.packets:
                _references(conn, packet.revision_id, packet.fields["metadata"].get("references", []), config.namespace_id, config.scope)
                conn.execute("UPDATE doctrine_entity SET draft_revision_id=? WHERE id=?", (packet.revision_id, packet.entity_id))
        heads = dict(conn.execute("SELECT id,COALESCE(draft_revision_id,published_revision_id) FROM doctrine_entity "
                                  "WHERE namespace_id=? AND audience=?", (config.namespace_id, config.scope)))
        revisions = {revision: read_revision(conn, revision) for revision in heads.values()}
        references = verify_reference_graph(revisions, heads)
        sources, mapping = [], []
        for document in documents:
            raw, framing = render_source_candidate(document, config)
            members = [{"entity_id": packet.entity_id, "revision_id": packet.revision_id,
                        "revision_sha256": packet.fields["revision_sha256"]} for packet in document.packets]
            sources.append({"path": document.path, "metadata": document.metadata, "before_sha256": document.sha256,
                "original": base64.b64encode(document.raw).decode(), "content": base64.b64encode(raw).decode(),
                "after_sha256": hashlib.sha256(raw).hexdigest(), "framing": framing, "members": members,
                "ownership": document.metadata["edit_ownership"],
                "integrity": {packet.entity_id: item_entry(packet.fields) for packet in document.packets}})
            mapping.extend({"entity_id": packet.entity_id, "revision_id": packet.revision_id, **origins[packet.entity_id]}
                           for packet in document.packets)
            if confined_path(root, document.path).read_bytes() != document.raw:
                archive_denial(display.text('core.manage.source_workflow.migration.changed'))
        payload = {"input_sha256": fingerprint, "namespace_id": config.namespace_id, "noun": noun,
                   "sources": sources, "identity_map": mapping, "references": references, "findings": findings, "published": False}
        saved = save_archive(conn, request_id=request_id, kind="source_migration", payload=payload, created_at=stamp)
        return {"status": "OK", "archive_id": saved["id"], "payload_sha256": saved["payload_sha256"], "replayed": False,
                "findings": findings}

    return write_tx(operation)
