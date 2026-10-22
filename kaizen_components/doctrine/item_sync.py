"""Archive complete supplied files and save individually valid exact drafts."""

from kaizen_components import message_display as messages
from kaizen_components.denial_display import attach_denial

import hashlib
import json
from typing import NoReturn

from ..db import now, write_tx
from ..denials import KaizenDenied
from ..paths import relative_posix, shown_error
from .authoring_context import authoring_target
from .authored_hashes import canonical_bytes, envelope_sha256
from .sync_packets import sync_candidates
from .item_drafts import prepare_draft_write
from .item_metadata import validate_assignments, validate_item_metadata
from .item_overlap import overlap_findings
from .portable_metadata import document_targets
from .integrity_manifest import load_manifest

ACTION = "supply a new request_id for changed file bytes or destination inputs; inspect each retained item finding"


_OWNED_ACTION = ACTION


def _deny(reason) -> NoReturn:
    action = ACTION if ACTION is not _OWNED_ACTION else messages.text('core.manage.integrity_messages.sync.action')
    raise attach_denial(KaizenDenied("DENIED_RULE_SYNC", {
        "reason": reason.canonical if isinstance(reason, messages.Message) else reason,
        "required_action": action.canonical if isinstance(action, messages.Message) else action,
    }, exit_code=2), reason=reason, required_action=action)


def _result(conn, request_id):
    row = conn.execute("SELECT source_path,source_bytes,source_sha256 FROM doctrine_sync_source WHERE request_id=?",
                       (request_id,)).fetchone()
    if row is None or hashlib.sha256(row[1]).hexdigest() != row[2]:
        _deny(messages.text('core.manage.integrity_messages.sync.original'))
    items = []
    for number, start, end, body_start, body_end, revision, findings in conn.execute(
            "SELECT item_number,packet_start,packet_end,body_start,body_end,revision_id,findings_json "
            "FROM doctrine_sync_item WHERE request_id=? ORDER BY item_number", (request_id,)):
        items.append({"item_number": number, "packet_span": [start, end],
                      "body_span": [body_start, body_end] if body_start is not None else None,
                      "revision_id": revision, "findings": json.loads(findings)})
    return {"status": "OK", "request_id": request_id, "source_path": row[0], "source_sha256": row[2], "items": items}


def sync_file(*, source_path, request_id, document, path, root, config, kind, first_order=1) -> dict:
    authoring_target(root, config, path, document, kind)
    if not isinstance(request_id, str) or not request_id.strip() or type(first_order) is not int or first_order < 1:
        _deny(messages.text('core.manage.integrity_messages.sync.fields'))
    source = relative_posix(root, source_path)
    raw = source_path.read_bytes()
    checksum = hashlib.sha256(raw).hexdigest()
    integrity = load_manifest(root, config).get(document["document_id"], {})
    fingerprint = envelope_sha256({"source": source, "source_sha256": checksum, "document": document,
        "path": path, "namespace_id": config.namespace_id, "scope": config.scope, "kind": kind,
        "first_order": first_order, "integrity": integrity})
    candidates = sync_candidates(raw, source, kind)

    def operation(conn, attempt):
        previous = conn.execute("SELECT request_sha256 FROM doctrine_sync_source WHERE request_id=?", (request_id,)).fetchone()
        if previous:
            if previous != (fingerprint,):
                _deny(messages.text('core.manage.integrity_messages.sync.request'))
            return _result(conn, request_id) | {"replayed": True}
        conn.execute("INSERT INTO doctrine_sync_source VALUES (?,?,?,?,?,?,?,?,?)", (
            request_id, config.namespace_id, config.scope, kind, source, raw, checksum, fingerprint, now()))
        for number, candidate in enumerate(candidates, 1):
            revision, findings = None, list(candidate.findings)
            if candidate.fields is not None:
                conn.execute("SAVEPOINT sync_item")
                try:
                    fields = candidate.fields
                    validate_item_metadata(kind, fields.get("metadata"), scope=config.scope,
                                           targets=document_targets(document))
                    entity = fields.get("entity_id")
                    existing = conn.execute("SELECT id FROM doctrine_entity WHERE id=?", (entity,)).fetchone() if entity else None
                    display = fields.get("placement", {}).get("display_id", fields.get("display_id"))
                    payload = {"request_id": request_id + "/item/" + str(number), "body": candidate.body,
                               "term": fields.get("term", ""), "metadata": fields["metadata"],
                               "placement": {"document_id": document["document_id"], "display_id": display,
                                             "order": first_order + number - 1}}
                    if existing:
                        published = integrity.get(entity, {}).get("revision")
                        payload |= {"entity_id": entity, "expected_revision_id":
                                    "revision_" + published if published else None}
                    result = prepare_draft_write(payload, kind=kind, namespace_id=config.namespace_id,
                                                 audience=config.scope)(conn, attempt)
                    validate_assignments(conn, config.namespace_id, config.scope, config.display_id_pattern)
                    revision = result["revision"]["id"]
                    findings.extend(overlap_findings(conn, result["revision"], min_percent=config.comparison_min_percent,
                                                      min_words=config.comparison_min_words))
                    conn.execute("RELEASE SAVEPOINT sync_item")
                except (KaizenDenied, TypeError, ValueError, AttributeError) as error:
                    conn.execute("ROLLBACK TO SAVEPOINT sync_item")
                    conn.execute("RELEASE SAVEPOINT sync_item")
                    findings.append({"code": error.code, **error.fields} if isinstance(error, KaizenDenied)
                                    else {"reason": "invalid item metadata", "detail": shown_error(error)})
            body_start, body_end = candidate.body_span if candidate.body_span else (None, None)
            conn.execute("INSERT INTO doctrine_sync_item VALUES (?,?,?,?,?,?,?,?)", (
                request_id, number, *candidate.packet_span, body_start, body_end, revision, canonical_bytes(findings).decode()))
        return _result(conn, request_id) | {"replayed": False}

    return write_tx(operation)
