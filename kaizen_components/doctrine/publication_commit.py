"""Record verified document snapshots and advance exact approved item heads atomically."""

from typing import NoReturn

from kaizen_components import message_display as display
from kaizen_components.denial_display import attach_denial

from ..denials import KaizenDenied
from .application_authorization import consume_authorization
from .application_selection import published_document
from .authored_hashes import canonical_bytes, envelope_sha256
from .document_operations import prepare_document
from .item_store import read_revision

ACTION = "reload current publication heads and Scope authorization before retrying the selected revisions"

DELETION_TABLES = (
    ("doctrine_draft_request", "entity_id", "doctrine_draft_request_no_delete"),
    ("doctrine_reference", "target_entity_id", "doctrine_reference_no_delete"),
    ("doctrine_membership", "entity_id", "doctrine_membership_no_delete"),
    ("doctrine_revision", "entity_id", "doctrine_revision_no_delete"),
    ("doctrine_entity", "id", "doctrine_entity_identity_delete"),
)


_OWNED_ACTION = ACTION


def _action():
    if ACTION is not _OWNED_ACTION:
        return ACTION
    return display.text('core.manage.publication_messages.commit.action')


def _deny(reason) -> NoReturn:
    action = _action()
    raise attach_denial(KaizenDenied('DENIED_RULE_PUBLICATION_COMMIT', {
        "reason": reason.canonical if isinstance(reason, display.Message) else reason,
        "required_action": action.canonical if isinstance(action, display.Message) else action,
    }, exit_code=2), reason=reason, required_action=action)


def revalidate_authorization(conn, request, namespace_id):
    if "template_sync" in request:
        from .publication_template import revalidate_template

        revalidate_template(conn, request["template_sync"], namespace_id)
    if "published_snapshot" in request:
        from .published_generation import read_generation, snapshot_heads

        read_generation(conn, namespace_id=namespace_id, scope=request["scope"], request_id=request["source_generation_id"])
        if snapshot_heads(conn, namespace_id, request["scope"]) != request["published_snapshot"]:
            _deny(display.text('core.manage.publication_messages.commit.selection'))
        return
    consume_authorization(conn, [{"qa_id": source["id"], "content_hash": source["content_hash"]}
                                 for source in request["authorization"]], namespace_id=namespace_id,
                          items=request["selected_revisions"], documents=request["authorized_documents"])
    for identity, expected in _expected_heads(request):
        if conn.execute("SELECT published_revision_id FROM doctrine_entity WHERE id=?", (identity,)).fetchone() != (expected,):
            _deny(display.text('core.manage.publication_messages.commit.item_head'))
    for wrapper in request["operations"]:
        current = published_document(conn, wrapper["operation"]["metadata"]["document_id"])
        if (current["id"] if current else None) != wrapper["expected_revision_id"]:
            _deny(display.text('core.manage.publication_messages.commit.document_head'))


def commit_selection(conn, request, *, root, config, created_at):
    for wrapper in request["operations"]:
        operation = wrapper["operation"]
        if operation.get("remove") is True:
            conn.execute("UPDATE doctrine_document SET published_revision_id=NULL WHERE id=?", (operation["metadata"]["document_id"],))
            continue
        revisions = {member["revision_id"]: read_revision(conn, member["revision_id"]) for member in operation.get("members", [])}
        noun = request["noun"]
        if noun == "migration":
            noun = "definitions" if operation["metadata"]["kind"] == "definitions" else "rules"
        prepared = prepare_document(root, config, operation, revisions, noun=noun)
        expected = next(output for output in request["outputs"] if output["path"] == prepared.path)
        if prepared.file_sha256 != expected["after_sha256"]:
            _deny(display.text('core.manage.publication_messages.commit.bytes'))
        identity = prepared.metadata["document_id"]
        previous = conn.execute("SELECT id,revision_number,revision_sha256 FROM doctrine_document_revision "
                                "WHERE document_id=? ORDER BY revision_number DESC LIMIT 1", (identity,)).fetchone()
        number = previous[1] + 1 if previous else 1
        predecessor = {"revision_id": previous[0], "sha256": previous[2]} if previous else None
        framing = operation.get("framing", [])
        envelope = {"document_id": identity, "path": prepared.path, "metadata": prepared.metadata,
                    "framing": framing, "members": list(prepared.members), "file_sha256": prepared.file_sha256,
                    "predecessor": predecessor}
        checksum = envelope_sha256(envelope)
        revision_id = "document_revision_" + checksum
        if conn.execute("SELECT id FROM doctrine_document WHERE id=?", (identity,)).fetchone() is None:
            conn.execute("INSERT INTO doctrine_document (id,namespace_id,audience,kind,created_at) VALUES (?,?,?,?,?)",
                         (identity, config.namespace_id, config.scope, prepared.metadata["kind"], created_at))
        conn.execute("INSERT INTO doctrine_document_revision VALUES (?,?,?,?,?,?,?,?,?,?,?)", (
            revision_id, identity, number, prepared.path, canonical_bytes(prepared.metadata).decode(),
            canonical_bytes(framing).decode(), prepared.file_sha256, checksum,
            predecessor["revision_id"] if predecessor else None, predecessor["sha256"] if predecessor else None, created_at))
        for position, member in enumerate(prepared.members, 1):
            conn.execute("INSERT INTO doctrine_membership VALUES (?,?,?,?)", (revision_id, position, member["entity_id"], member["revision_id"]))
        conn.execute("UPDATE doctrine_document SET published_revision_id=? WHERE id=?", (revision_id, identity))
    for item in request["selected_revisions"]:
        conn.execute("UPDATE doctrine_entity SET published_revision_id=?, "
                     "draft_revision_id=CASE WHEN draft_revision_id=? THEN NULL ELSE draft_revision_id END WHERE id=?",
                     (item["revision_id"], item["revision_id"], item["entity_id"]))
    _delete_entities(conn, request.get("deletions", []))
    if "template_sync" in request:
        from .publication_template import commit_template

        commit_template(conn, request["template_sync"], namespace_id=config.namespace_id, created_at=created_at)


def _expected_heads(request):
    """Every entity whose published head the request pins: the selected items and the deletions."""
    return list(request["expected_heads"].items()) + [(deletion["entity_id"], deletion["expected_revision_id"])
                                                      for deletion in request.get("deletions", [])]


def _delete_entities(conn, deletions):
    """Every row of each deleted entity leaves the doctrine tables inside the publication's transaction: its draft
    requests, the references it owns or targets, its memberships in every document revision, its revisions and the
    entity itself, with the delete guards of exactly those tables suspended and recreated from their stored DDL."""
    if not deletions:
        return
    guards = []
    for table, _column, guard in DELETION_TABLES:
        row = conn.execute("SELECT name,sql FROM sqlite_master WHERE type='trigger' AND tbl_name=? AND name=?",
                           (table, guard)).fetchone()
        if row is not None:
            conn.execute(f'DROP TRIGGER "{row[0]}"')
            guards.append(row[1])
    for deletion in deletions:
        identity = deletion["entity_id"]
        head = conn.execute("SELECT published_revision_id FROM doctrine_entity WHERE id=?", (identity,)).fetchone()
        if head != (deletion["expected_revision_id"],):
            _deny(display.text('core.manage.publication_messages.commit.item_head'))
        conn.execute("DELETE FROM doctrine_reference WHERE owner_revision_id IN (SELECT id FROM doctrine_revision WHERE entity_id=?)",
                     (identity,))
        for table, column, _guard in DELETION_TABLES:
            conn.execute(f'DELETE FROM "{table}" WHERE "{column}"=?', (identity,))
    for ddl in guards:
        conn.execute(ddl)
