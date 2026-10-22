"""Journal the collection integrity manifest alongside its selected source documents."""
from __future__ import annotations

import hashlib

from .exact_packets import _deny, packet_fields
from .integrity_manifest import item_entry, load_manifest, manifest_path, render_manifest
from .item_store import read_revision
from .source_configuration import confined_path


def published_manifest(conn, config) -> dict:
    documents = {}
    rows = conn.execute("SELECT d.id,r.path,r.id FROM doctrine_document d JOIN doctrine_document_revision r "
                        "ON r.id=d.published_revision_id WHERE d.namespace_id=? AND d.audience=? "
                        "AND d.kind IN ('rules','definitions')", (config.namespace_id, config.scope)).fetchall()
    for document, path, revision in rows:
        if path in config.adapters:
            continue
        entries = {}
        for (item,) in conn.execute("SELECT item_revision_id FROM doctrine_membership WHERE document_revision_id=? "
                                    "ORDER BY position", (revision,)).fetchall():
            record = read_revision(conn, item)
            fields = packet_fields(**{key: record[key] for key in (
                "entity_id", "kind", "body", "term", "metadata", "placement", "predecessor")})
            entries[record["entity_id"]] = item_entry(fields)
        if entries:
            documents[document] = entries
    return documents


def attach_manifest(conn, prepared, root, config) -> None:
    current = published_manifest(conn, config)
    path = manifest_path(config)
    target = confined_path(root, path)
    if target.exists():
        if load_manifest(root, config) != current:
            _deny(path, "hash", field="published integrity manifest")
    elif set(current) - {document.metadata["document_id"] for document in prepared.documents}:
        _deny(path, "shape", field="missing collection manifest; select the complete collection for repair")
    proposed = dict(current)
    for document in prepared.documents:
        identity = document.metadata["document_id"]
        if document.raw is None:
            proposed.pop(identity, None)
        elif document.integrity:
            proposed[identity] = document.integrity
    if not proposed and not target.exists():
        return
    data = render_manifest(proposed)
    prepared.files[path] = data
    prepared.request["outputs"].append({"path": path,
        "before_sha256": hashlib.sha256(target.read_bytes()).hexdigest() if target.exists() else None,
        "after_sha256": hashlib.sha256(data).hexdigest()})
