"""Record a configured source's current exact spans as drafts chained to each entity's head, without writing the file."""

from typing import NoReturn

from kaizen_components import message_display as display
from kaizen_components.denial_display import attach_denial

from ..db import now, write_tx
from ..denials import KaizenDenied
from .authored_hashes import canonical_bytes, envelope_sha256
from .exact_packets import packet_fields
from .item_drafts import _references
from .item_metadata import validate_item_metadata
from .item_store import read_revision
from .portable_metadata import document_targets
from .published_import import _insert_item
from .source_configuration import confined_path
from .structural_sources import read_structural_source

ACTION = "name a configured source path with a stable request_id at project scope; the file is read through its adapter and never written"
PROVENANCE = {"kind": "source_sync", "owner_review": "unknown"}


_OWNED_ACTION = ACTION


def _action():
    if ACTION is not _OWNED_ACTION:
        return ACTION
    return display.text('core.manage.source_workflow.sync.action')


def _deny(reason, **fields) -> NoReturn:
    action = _action()
    raise attach_denial(KaizenDenied("DENIED_RULE_SOURCE_SYNC", {
        "reason": reason.canonical if isinstance(reason, display.Message) else reason,
        **fields, "required_action": action.canonical if isinstance(action, display.Message) else action}, exit_code=2),
        reason=reason, required_action=action)


def _recorded_items(conn, request_id):
    rows = conn.execute("SELECT i.item_number,r.entity_id,i.revision_id,r.revision_sha256,i.packet_start,i.packet_end,i.body_start,i.body_end "
                        "FROM doctrine_sync_item i JOIN doctrine_revision r ON r.id=i.revision_id "
                        "WHERE i.request_id=? ORDER BY i.item_number", (request_id,)).fetchall()
    return [{"item_number": row[0], "entity_id": row[1], "revision_id": row[2], "revision_sha256": row[3],
             "packet_span": [row[4], row[5]], "body_span": [row[6], row[7]]} for row in rows]


def _resolve(conn, document, packet, config, stamp):
    """Return the revision holding the packet's exact content: the entity head when unchanged, else a draft chained to it."""
    entity = conn.execute("SELECT namespace_id,audience,kind,draft_revision_id,published_revision_id FROM doctrine_entity WHERE id=?",
                          (packet.entity_id,)).fetchone()
    if entity is None:
        conn.execute("INSERT INTO doctrine_entity (id,namespace_id,audience,kind,created_at) VALUES (?,?,?,?,?)",
                     (packet.entity_id, config.namespace_id, config.scope, packet.kind, stamp))
    elif entity[:3] != (config.namespace_id, config.scope, packet.kind):
        _deny(display.text('core.manage.source_workflow.sync.identity'), entity_id=packet.entity_id)
    head = (entity[3] or entity[4]) if entity else None
    if head is None:
        _insert_item(conn, document, packet, config, stamp, provenance=PROVENANCE | {"body_span": list(packet.body_span)})
        _references(conn, packet.revision_id, packet.fields["metadata"].get("references", []), config.namespace_id, config.scope)
        conn.execute("UPDATE doctrine_entity SET draft_revision_id=? WHERE id=?", (packet.revision_id, packet.entity_id))
        return packet.revision_id
    current = read_revision(conn, head)
    if current["body"] == packet.body and all(current[key] == packet.fields[key] for key in ("term", "metadata", "placement")):
        return head
    fields = packet_fields(entity_id=packet.entity_id, kind=packet.kind, body=packet.body, term=packet.fields["term"],
                           metadata=packet.fields["metadata"], placement=packet.fields["placement"],
                           predecessor={"revision_id": head, "sha256": current["revision_sha256"]})
    validate_item_metadata(packet.kind, fields["metadata"], scope=config.scope, targets=document_targets(document.metadata))
    conn.execute("INSERT INTO doctrine_revision VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", (
        fields["revision_id"], packet.entity_id, current["revision_number"] + 1, packet.body, fields["term"],
        canonical_bytes(fields["metadata"]).decode(), canonical_bytes(fields["placement"]).decode(), fields["body_sha256"],
        fields["revision_sha256"], head, current["revision_sha256"], stamp))
    _references(conn, fields["revision_id"], fields["metadata"].get("references", []), config.namespace_id, config.scope)
    conn.execute("UPDATE doctrine_entity SET draft_revision_id=? WHERE id=?", (fields["revision_id"], packet.entity_id))
    read_revision(conn, fields["revision_id"])
    return fields["revision_id"]


def sync_source(*, request_id, path, root, config, noun="rules") -> dict:
    if not isinstance(request_id, str) or not request_id.strip() or config.scope != "project":
        _deny(display.text('core.manage.source_workflow.sync.request'))
    adapter = config.adapters.get(path) if isinstance(path, str) else None
    if adapter is None:
        _deny(display.text('core.manage.source_workflow.sync.path'), path=path)
    if adapter["metadata"].get("kind") != noun:
        _deny(display.text('core.manage.source_workflow.sync.noun'), path=path, kind=adapter["metadata"].get("kind"))
    kind = "rule" if noun == "rules" else "definition"
    raw = confined_path(root, path).read_bytes()
    document = read_structural_source(path, raw, adapter)
    fingerprint = envelope_sha256({"path": path, "source_sha256": document.sha256, "namespace_id": config.namespace_id})
    result = {"status": "OK", "request_id": request_id, "source_path": path, "source_sha256": document.sha256}

    def operation(conn, _attempt):
        previous = conn.execute("SELECT request_sha256 FROM doctrine_sync_source WHERE request_id=?", (request_id,)).fetchone()
        if previous:
            if previous != (fingerprint,):
                _deny(display.text('core.manage.source_workflow.sync.replay'))
            return result | {"items": _recorded_items(conn, request_id), "replayed": True}
        stamp = now()
        conn.execute("INSERT INTO doctrine_sync_source VALUES (?,?,?,?,?,?,?,?,?)", (
            request_id, config.namespace_id, config.scope, kind, path, raw, document.sha256, fingerprint, stamp))
        for number, packet in enumerate(document.packets, 1):
            revision_id = _resolve(conn, document, packet, config, stamp)
            conn.execute("INSERT INTO doctrine_sync_item VALUES (?,?,?,?,?,?,?,?)", (
                request_id, number, *packet.packet_span, *packet.body_span, revision_id, "[]"))
        return result | {"items": _recorded_items(conn, request_id), "replayed": False}

    return write_tx(operation)
