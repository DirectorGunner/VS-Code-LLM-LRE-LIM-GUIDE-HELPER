"""Read exact completed publication generations without mixing current drafts or history."""

from kaizen_components import message_display as display
from kaizen_components.denial_display import attach_denial

import json
from typing import NoReturn

from ..db import read_retry
from ..denials import KaizenDenied
from .item_integrity import document_findings
from .item_references import verify_reference_graph
from .item_store import read_revision
from .publication_journal import publication

ACTION = "select a completed publication in this namespace or restore its intact generation evidence"


_OWNED_ACTION = ACTION


def _action():
    if ACTION is not _OWNED_ACTION:
        return ACTION
    return display.text('core.manage.generation_messages.generation.action')


def _deny(reason) -> NoReturn:
    action = _action()
    raise attach_denial(KaizenDenied('DENIED_RULE_GENERATION', {
        "reason": reason.canonical if isinstance(reason, display.Message) else reason,
        "required_action": action.canonical if isinstance(action, display.Message) else action,
    }, exit_code=2), reason=reason, required_action=action)


def snapshot_heads(conn, namespace_id, scope) -> dict:
    items = dict(conn.execute("SELECT id,published_revision_id FROM doctrine_entity "
                              "WHERE namespace_id=? AND audience=? AND published_revision_id IS NOT NULL", (namespace_id, scope)))
    documents = dict(conn.execute("SELECT id,published_revision_id FROM doctrine_document "
                                  "WHERE namespace_id=? AND audience=? AND published_revision_id IS NOT NULL", (namespace_id, scope)))
    return {"published_heads": items, "published_documents": documents}


def read_generation(conn, *, namespace_id, scope="project", request_id=None) -> dict:
    current_request = request_id
    if current_request is None:
        row = conn.execute("SELECT p.request_id FROM doctrine_publication p JOIN doctrine_publication_event e "
                           "ON e.request_id=p.request_id WHERE p.namespace_id=? AND e.state='completed' "
                           "AND json_extract(p.request_json,'$.scope')=? ORDER BY e.created_at DESC,p.request_id DESC LIMIT 1",
                           (namespace_id, scope)).fetchone()
        if row is None:
            if any(snapshot_heads(conn, namespace_id, scope).values()):
                _deny(display.text('core.manage.generation_messages.generation.heads_without_generation'))
            return {"generation_id": None, "items": {}, "documents": {}, "references": {}}
        current_request = row[0]
    record = publication(conn, current_request)
    if record is None or record["state"] != "completed" or record["namespace_id"] != namespace_id or record["request"]["scope"] != scope:
        _deny(display.text('core.manage.generation_messages.generation.missing'))
    snapshot = record["events"][-1]["details"]
    if set(snapshot) != {"published_heads", "published_documents"}:
        _deny(display.text('core.manage.generation_messages.generation.selections'))
    if request_id is None and snapshot != snapshot_heads(conn, namespace_id, scope):
        _deny(display.text('core.manage.generation_messages.generation.heads_changed'))
    items = {identity: read_revision(conn, revision) for identity, revision in snapshot["published_heads"].items()}
    for identity, item in items.items():
        if (item["entity_id"], item["namespace_id"], item["audience"]) != (identity, namespace_id, scope):
            _deny(display.text('core.manage.generation_messages.generation.identity'))
    revisions, pending = {item["id"]: item for item in items.values()}, list(items.values())
    while pending:
        item = pending.pop()
        for reference in item["metadata"].get("references", []):
            revision = reference.get("revision_id")
            if revision is not None and revision not in revisions:
                revisions[revision] = read_revision(conn, revision)
                pending.append(revisions[revision])
    references = verify_reference_graph(revisions, snapshot["published_heads"])
    documents = {}
    for identity, revision in snapshot["published_documents"].items():
        cursor = conn.execute("SELECT d.namespace_id,d.audience,r.* FROM doctrine_document d "
                              "JOIN doctrine_document_revision r ON r.document_id=d.id WHERE r.id=? AND d.id=?", (revision, identity))
        row = cursor.fetchone()
        if row is None or row[:2] != (namespace_id, scope) or document_findings(conn, revision):
            _deny(display.text('core.manage.generation_messages.generation.document'))
        document = dict(zip((column[0] for column in cursor.description), row, strict=True))
        document["metadata"] = json.loads(document.pop("metadata_json"))
        document["framing"] = json.loads(document.pop("framing_json"))
        documents[identity] = document
    return {"generation_id": current_request, "items": items, "documents": documents, "references": references}


def published_generation(*, namespace_id, scope="project", request_id=None):
    return read_retry(lambda conn: read_generation(conn, namespace_id=namespace_id, scope=scope, request_id=request_id))
