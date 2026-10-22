"""Typed individual draft writes; publication heads and source files never change here."""

from kaizen_components.language_text import word

import json
from typing import NoReturn

from ..db import now, write_tx
from ..denials import KaizenDenied
from ..planning_support import creator_provenance
from .authored_hashes import canonical_bytes, envelope_sha256
from .exact_packets import packet_fields, render_packet
from .item_references import validate_references
from .item_store import allocate_identity, read_revision
from .portable_metadata import IDENTITY

FIELDS = {"request_id", "entity_id", "expected_revision_id", "body", "term", "metadata", "placement"}
TEXT = {
    "shape": "provide one rule or definition body, metadata, placement and stable request_id",
    "stale": "return the current item revision and save against that expected_revision_id",
    "request": "use a new request_id for changed draft inputs",
    "identity": "select an existing item in the current noun and namespace",
    "reference": "create the target identity first and reference a matching namespace and historical revision",
}

_OWNED_TEXT = TEXT
_DEFAULT_TEXT = TEXT.copy()


def _text(reason):
    value = TEXT[reason]
    if TEXT is not _OWNED_TEXT or reason not in _DEFAULT_TEXT or value != _DEFAULT_TEXT[reason]:
        return value
    if reason == 'shape':
        return word('runtime.manage.doctrine_authoring.item_drafts.shape')
    if reason == 'stale':
        return word('runtime.manage.doctrine_authoring.item_drafts.stale')
    if reason == 'request':
        return word('runtime.manage.doctrine_authoring.item_drafts.request')
    if reason == 'identity':
        return word('runtime.manage.doctrine_authoring.item_drafts.identity')
    if reason == 'reference':
        return word('runtime.manage.doctrine_authoring.item_drafts.reference')


def _deny(reason: str, **details) -> NoReturn:
    raise KaizenDenied("DENIED_RULE_DRAFT_" + reason.upper(),
                       {**details, "required_action": _text(reason)}, exit_code=2)


def _references(conn, revision_id, references, namespace_id, audience):
    validate_references(references)
    for order, reference in enumerate(references, 1):
        entity = conn.execute("SELECT namespace_id,audience FROM doctrine_entity WHERE id=?",
                              (reference["entity_id"],)).fetchone()
        if entity != (namespace_id, audience):
            _deny("reference", entity_id=reference["entity_id"])
        if "revision_id" in reference:
            pinned = conn.execute("SELECT entity_id,revision_sha256 FROM doctrine_revision WHERE id=?",
                                  (reference["revision_id"],)).fetchone()
            if pinned != (reference["entity_id"], reference["revision_sha256"]):
                _deny("reference", entity_id=reference["entity_id"])
        conn.execute("INSERT INTO doctrine_reference VALUES (?,?,?,?,?)",
                     (revision_id, order, reference["entity_id"], reference.get("revision_id"), reference.get("revision_sha256")))


def prepare_draft_write(payload: dict, *, kind: str, namespace_id: str, audience: str,
                        operation_sha256: str | None = None):
    if type(payload) is not dict or set(payload) - FIELDS or not {"request_id", "body", "metadata", "placement"} <= payload.keys():
        _deny("shape")
    if kind not in ("rule", "definition") or audience not in ("project", "machine") or \
            not isinstance(namespace_id, str) or not namespace_id.strip() or (audience == "machine" and kind != "rule"):
        _deny("shape")
    if not isinstance(payload["request_id"], str) or not payload["request_id"].strip() or not isinstance(payload["body"], str):
        _deny("shape")
    if type(payload["metadata"]) is not dict or type(payload["placement"]) is not dict or \
            not isinstance(payload.get("term", ""), str):
        _deny("shape")
    if payload.get("entity_id") is not None and (not isinstance(payload["entity_id"], str)
                                                or IDENTITY.fullmatch(payload["entity_id"]) is None):
        _deny("shape")
    try:
        held = json.loads(canonical_bytes(payload))
    except (TypeError, ValueError, UnicodeEncodeError):
        _deny("shape")
    fingerprint = envelope_sha256({"namespace_id": namespace_id, "audience": audience, "kind": kind,
                                   "payload": held, "operation_sha256": operation_sha256})
    provenance, created = creator_provenance().as_dict(), now()

    def operation(conn, _attempt):
        repeated = conn.execute("SELECT request_sha256,revision_id FROM doctrine_draft_request WHERE request_id=?",
                                (held["request_id"],)).fetchone()
        if repeated:
            if repeated[0] != fingerprint:
                _deny("request", request_id=held["request_id"])
            return {"status": "OK", "revision": read_revision(conn, repeated[1]), "replayed": True}
        entity_id = held.get("entity_id")
        previous, number = None, 1
        if entity_id is None:
            if held.get("expected_revision_id") is not None:
                _deny("stale")
            entity_id = allocate_identity(conn, namespace_id, kind)
            conn.execute("INSERT INTO doctrine_entity (id,namespace_id,audience,kind,created_at) VALUES (?,?,?,?,?)",
                         (entity_id, namespace_id, audience, kind, created))
        else:
            current = conn.execute("SELECT namespace_id,audience,kind,draft_revision_id,published_revision_id "
                                   "FROM doctrine_entity WHERE id=?", (entity_id,)).fetchone()
            if current is None or current[:3] != (namespace_id, audience, kind):
                _deny("identity", entity_id=entity_id)
            head = current[3] or current[4]
            if not head or held.get("expected_revision_id") != head:
                _deny("stale", entity_id=entity_id, current_revision_id=head)
            previous_record = read_revision(conn, head)
            previous = {"revision_id": head, "sha256": previous_record["revision_sha256"]}
            number = previous_record["revision_number"] + 1
        fields = packet_fields(entity_id=entity_id, kind=kind, body=held["body"], term=held.get("term", ""),
                               metadata=held["metadata"], placement=held["placement"], predecessor=previous)
        # This validation returns bytes only; it never creates a developing document.
        render_packet(kind, fields, held["body"])
        revision_id = fields["revision_id"]
        conn.execute("INSERT INTO doctrine_revision VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", (
            revision_id, entity_id, number, held["body"], fields["term"], canonical_bytes(fields["metadata"]).decode(),
            canonical_bytes(fields["placement"]).decode(), fields["body_sha256"], fields["revision_sha256"],
            previous["revision_id"] if previous else None, previous["sha256"] if previous else None, created))
        _references(conn, revision_id, held["metadata"].get("references", []), namespace_id, audience)
        conn.execute("UPDATE doctrine_entity SET draft_revision_id=? WHERE id=?", (revision_id, entity_id))
        conn.execute("INSERT INTO doctrine_draft_request VALUES (?,?,?,?,?,?,?)",
                     (held["request_id"], namespace_id, fingerprint, entity_id, revision_id,
                      canonical_bytes(provenance).decode(), created))
        return {"status": "OK", "revision": read_revision(conn, revision_id), "replayed": False}

    return operation


def save_draft(payload: dict, *, kind: str, namespace_id: str, audience: str) -> dict:
    return write_tx(prepare_draft_write(payload, kind=kind, namespace_id=namespace_id, audience=audience))
