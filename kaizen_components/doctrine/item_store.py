"""Exact revision readback and transactional permanent identity allocation."""

from kaizen_components.language_text import word

import json
from uuid import uuid4

from ..denials import KaizenDenied
from .authored_hashes import body_sha256, envelope_sha256, revision_envelope
from .import_origin import include_import_origin

TEXT = {
    "missing": "select an existing exact item revision",
    "integrity": "restore the intact authored revision before returning or publishing it",
}

_OWNED_TEXT = TEXT
_DEFAULT_TEXT = TEXT.copy()


def _text(reason):
    value = TEXT[reason]
    if TEXT is not _OWNED_TEXT or reason not in _DEFAULT_TEXT or value != _DEFAULT_TEXT[reason]:
        return value
    if reason == 'missing':
        return word('runtime.manage.doctrine_authoring.item_store.missing')
    if reason == 'integrity':
        return word('runtime.manage.doctrine_authoring.item_store.integrity')


def allocate_identity(conn, namespace_id: str, kind: str) -> str:
    while True:
        identity = _next_identity(conn, namespace_id, kind)
        if conn.execute("SELECT 1 FROM doctrine_entity WHERE id=?", (identity,)).fetchone() is None:
            return identity


def _next_identity(conn, namespace_id, kind):
    conn.execute(
        "INSERT INTO doctrine_identity_counter (namespace_id,allocated) VALUES (?,1) "
        "ON CONFLICT(namespace_id) DO UPDATE SET allocated=allocated+1 RETURNING allocated", (namespace_id,)).fetchone()
    return f"{kind}_{uuid4().hex}"


def read_revision(conn, revision_id: str) -> dict:
    cursor = conn.execute(
        "SELECT r.*,e.kind,e.namespace_id,e.audience FROM doctrine_revision r "
        "JOIN doctrine_entity e ON e.id=r.entity_id WHERE r.id=?", (revision_id,))
    row = cursor.fetchone()
    if row is None:
        raise KaizenDenied("DENIED_RULE_REVISION_MISSING", {"revision_id": revision_id,
                           "required_action": _text('missing')}, exit_code=2)
    record = dict(zip((column[0] for column in cursor.description), row, strict=True))
    record["metadata"] = json.loads(record.pop("metadata_json"))
    record["placement"] = json.loads(record.pop("placement_json"))
    record["predecessor"] = ({"revision_id": record["previous_revision_id"], "sha256": record["previous_sha256"]}
                             if record["previous_revision_id"] is not None else None)
    include_import_origin(conn, record)
    envelope = revision_envelope(**{key: record[key] for key in (
        "entity_id", "kind", "body", "term", "metadata", "placement", "predecessor")})
    if body_sha256(record["body"]) != record["body_sha256"] or envelope_sha256(envelope) != record["revision_sha256"] \
            or record["id"] != "revision_" + record["revision_sha256"]:
        raise KaizenDenied("DENIED_RULE_REVISION_INTEGRITY", {"revision_id": revision_id,
                           "required_action": _text('integrity')}, exit_code=2)
    return record
