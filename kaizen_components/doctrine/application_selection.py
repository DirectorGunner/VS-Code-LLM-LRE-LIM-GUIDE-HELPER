"""Pin exact revisions, approved document inputs and current file/head baselines."""

from kaizen_components import message_display as display
from kaizen_components.denial_display import attach_denial

from dataclasses import dataclass
import hashlib
import json
from typing import NoReturn

from ..denials import KaizenDenied
from .application_authorization import consume_authorization
from .authored_hashes import envelope_sha256
from .document_operations import prepare_document
from .item_overlap import overlap_findings
from .item_references import verify_reference_graph
from .item_store import read_revision
from .source_configuration import confined_path

ACTION = "return current revisions and source fingerprints, then apply the exact Scope-approved selections"


_OWNED_ACTION = ACTION


def _action():
    if ACTION is not _OWNED_ACTION:
        return ACTION
    return display.text('core.manage.publication_messages.selection.action')


def _deny(reason) -> NoReturn:
    action = _action()
    raise attach_denial(KaizenDenied('DENIED_RULE_APPLICATION_SELECTION', {
        "reason": reason.canonical if isinstance(reason, display.Message) else reason,
        "required_action": action.canonical if isinstance(action, display.Message) else action,
    }, exit_code=2), reason=reason, required_action=action)


@dataclass(frozen=True)
class PreparedApplication:
    request: dict
    files: dict[str, bytes | None]
    documents: tuple


def published_document(conn, document_id):
    cursor = conn.execute("SELECT d.namespace_id,d.audience,d.kind,r.* FROM doctrine_document d "
                          "JOIN doctrine_document_revision r ON r.id=d.published_revision_id WHERE d.id=?", (document_id,))
    row = cursor.fetchone()
    if row is None:
        return None
    result = dict(zip((column[0] for column in cursor.description), row, strict=True))
    result["metadata"] = json.loads(result.pop("metadata_json"))
    result["framing"] = json.loads(result.pop("framing_json"))
    result["members"] = [dict(zip(("entity_id", "revision_id"), item, strict=True)) for item in conn.execute(
        "SELECT entity_id,item_revision_id FROM doctrine_membership WHERE document_revision_id=? ORDER BY position", (result["id"],))]
    return result


def _implicit_operation(conn, document_id, replacements):
    current = published_document(conn, document_id)
    if current is None:
        _deny(display.text('core.manage.publication_messages.selection.first'))
    members = []
    for member in current["members"]:
        revision = replacements.get(member["entity_id"]) or read_revision(conn, member["revision_id"])
        members.append({"entity_id": revision["entity_id"], "revision_id": revision["id"],
                        "revision_sha256": revision["revision_sha256"]})
    return {"operation": {"path": current["path"], "metadata": current["metadata"],
                           "framing": current["framing"], "members": members},
            "expected_revision_id": current["id"], "expected_file_sha256": current["file_sha256"]}


def prepare_application(conn, payload: dict, *, root, config, noun: str) -> PreparedApplication:
    required = {"items", "documents", "expected_heads", "authorization"}
    if type(payload) is not dict or set(payload) - {"deletions"} != required or noun not in ("rules", "definitions", "migration") or \
            any(type(payload[key]) is not list for key in ("items", "documents", "authorization")) or \
            type(payload.get("deletions", [])) is not list or \
            type(payload["expected_heads"]) is not dict or not (payload["items"] or payload["documents"]):
        _deny(display.text('core.manage.publication_messages.selection.fields'))
    replacements, selected = {}, []
    for choice in payload["items"]:
        if type(choice) is not dict or set(choice) != {"entity_id", "revision_id", "revision_sha256"} or \
                any(not isinstance(value, str) for value in choice.values()):
            _deny(display.text('core.manage.publication_messages.selection.item'))
        record = read_revision(conn, choice["revision_id"])
        if record["entity_id"] != choice["entity_id"] or record["revision_sha256"] != choice["revision_sha256"] or \
                record["namespace_id"] != config.namespace_id or record["audience"] != config.scope or \
                (noun != "migration" and record["kind"] != ("rule" if noun == "rules" else "definition")) or record["entity_id"] in replacements:
            _deny(display.text('core.manage.publication_messages.selection.identity'))
        replacements[record["entity_id"]] = record
        selected.append(dict(choice))
    if set(payload["expected_heads"]) != set(replacements):
        _deny(display.text('core.manage.publication_messages.selection.heads'))
    for identity, expected in payload["expected_heads"].items():
        actual = conn.execute("SELECT published_revision_id FROM doctrine_entity WHERE id=?", (identity,)).fetchone()
        if actual != (expected,):
            _deny(display.text('core.manage.publication_messages.selection.item_head'))
    explicit, operations = set(), list(payload["documents"])
    for wrapper in operations:
        if type(wrapper) is not dict or set(wrapper) != {"operation", "expected_revision_id", "expected_file_sha256"} \
                or type(wrapper["operation"]) is not dict or type(wrapper["operation"].get("metadata")) is not dict:
            _deny(display.text('core.manage.publication_messages.selection.operation'))
        identity = wrapper["operation"]["metadata"].get("document_id")
        if not isinstance(identity, str) or identity in explicit:
            _deny(display.text('core.manage.publication_messages.selection.document_identity'))
        explicit.add(identity)
    for identity in sorted({record["placement"]["document_id"] for record in replacements.values()} - explicit):
        operations.append(_implicit_operation(conn, identity, replacements))
    affected_documents = {wrapper["operation"]["metadata"]["document_id"] for wrapper in operations}
    for identity, expected in payload["expected_heads"].items():
        if expected is not None and read_revision(conn, expected)["placement"]["document_id"] not in affected_documents:
            _deny(display.text('core.manage.publication_messages.selection.move'))
    deleted = _deletions(conn, payload.get("deletions", []), config, replacements, operations, affected_documents)
    revisions = {record["id"]: record for record in replacements.values()}
    heads = dict(conn.execute("SELECT id,published_revision_id FROM doctrine_entity "
                              "WHERE namespace_id=? AND audience=? AND published_revision_id IS NOT NULL",
                              (config.namespace_id, config.scope)))
    heads.update({identity: record["id"] for identity, record in replacements.items()})
    for identity in deleted:
        heads.pop(identity)
        owners = {row[0] for row in conn.execute("SELECT owner_revision_id FROM doctrine_reference WHERE target_entity_id=?", (identity,))}
        if owners & set(heads.values()):
            _deny(display.text('core.manage.publication_messages.selection.deletion_referenced'))
    _load_references(conn, heads.values(), revisions)
    references = verify_reference_graph(revisions, heads)
    documents, files, outputs, approved_documents, covered = [], {}, [], [], set()
    for wrapper in operations:
        operation = wrapper["operation"]
        identity = operation["metadata"]["document_id"]
        current = published_document(conn, identity)
        if (current["id"] if current else None) != wrapper["expected_revision_id"]:
            _deny(display.text('core.manage.publication_messages.selection.document_head'))
        if current and (current["namespace_id"], current["audience"]) != (config.namespace_id, config.scope):
            _deny(display.text('core.manage.publication_messages.selection.namespace'))
        stored = conn.execute("SELECT namespace_id,audience,kind FROM doctrine_document WHERE id=?", (identity,)).fetchone()
        if stored and stored != (config.namespace_id, config.scope, operation["metadata"]["kind"]):
            _deny(display.text('core.manage.publication_messages.selection.namespace_kind'))
        if operation.get("remove") and (current is None or current["path"] != operation["path"]):
            _deny(display.text('core.manage.publication_messages.selection.removal'))
        path = operation["path"]
        source = confined_path(root, path)
        actual = hashlib.sha256(source.read_bytes()).hexdigest() if source.is_file() else None
        if actual != wrapper["expected_file_sha256"] or path in files:
            _deny(display.text('core.manage.publication_messages.selection.fingerprint'))
        document_noun = ("definitions" if operation["metadata"]["kind"] == "definitions" else "rules") if noun == "migration" else noun
        prepared = prepare_document(root, config, operation, revisions, noun=document_noun)
        expected_members = {entity for entity, revision in heads.items()
                            if revisions[revision]["placement"]["document_id"] == identity}
        if {member["entity_id"] for member in prepared.members} != expected_members:
            _deny(display.text('core.manage.publication_messages.selection.members'))
        for member in prepared.members:
            if heads.get(member["entity_id"]) != member["revision_id"] or member["entity_id"] in covered:
                _deny(display.text('core.manage.publication_messages.selection.revisions'))
            covered.add(member["entity_id"])
        if identity in explicit:
            approved_documents.append({"document_id": identity, "operation_sha256": envelope_sha256(wrapper)})
        documents.append(prepared)
        files[path] = prepared.raw
        outputs.append({"path": path, "before_sha256": actual, "after_sha256": prepared.file_sha256})
        if current and current["path"] != path:
            old_path = current["path"]
            if old_path in files:
                _deny(display.text('core.manage.publication_messages.selection.overlap'))
            files[old_path] = None
            outputs.append({"path": old_path, "before_sha256": current["file_sha256"], "after_sha256": None})
    if not set(replacements) <= covered:
        _deny(display.text('core.manage.publication_messages.selection.missing'))
    authorization = consume_authorization(conn, payload["authorization"], namespace_id=config.namespace_id,
                                          items=selected, documents=approved_documents)
    findings = []
    for record in replacements.values():
        findings.extend(overlap_findings(conn, record, min_percent=config.comparison_min_percent,
                                          min_words=config.comparison_min_words, published_only=True))
    request = {"selected_revisions": selected, "authorization": authorization, "expected_heads": payload["expected_heads"],
               "authorized_documents": approved_documents,
               "operations": operations, "outputs": outputs, "references": references,
               "deletions": [{"entity_id": identity, "expected_revision_id": revision} for identity, revision in deleted.items()],
               "findings": findings, "scope": config.scope, "noun": noun}
    return PreparedApplication(request, files, tuple(documents))


def _deletions(conn, entries, config, replacements, operations, affected_documents):
    """The entities the application deletes: each a published item of this namespace and scope, selected neither as an
    item nor twice, listed by no operation, and placed in a document the application rewrites."""
    listed = {member["entity_id"] for wrapper in operations for member in wrapper["operation"].get("members", [])}
    deleted = {}
    for entry in entries:
        if type(entry) is not dict or set(entry) != {"entity_id", "expected_revision_id"} or \
                any(not isinstance(value, str) for value in entry.values()) or \
                entry["entity_id"] in deleted or entry["entity_id"] in replacements:
            _deny(display.text('core.manage.publication_messages.selection.deletion'))
        row = conn.execute("SELECT namespace_id,audience,published_revision_id FROM doctrine_entity WHERE id=?",
                           (entry["entity_id"],)).fetchone()
        if row is None or row[2] is None or row[2] != entry["expected_revision_id"] or row[:2] != (config.namespace_id, config.scope):
            _deny(display.text('core.manage.publication_messages.selection.deletion_unpublished'))
        if entry["entity_id"] in listed:
            _deny(display.text('core.manage.publication_messages.selection.deletion_listed'))
        if read_revision(conn, row[2])["placement"]["document_id"] not in affected_documents:
            _deny(display.text('core.manage.publication_messages.selection.deletion_document'))
        deleted[entry["entity_id"]] = row[2]
    return deleted


def _load_references(conn, starting, revisions):
    pending = list(starting)
    expanded = set()
    while pending:
        revision_id = pending.pop()
        if revision_id in expanded:
            continue
        expanded.add(revision_id)
        record = revisions.setdefault(revision_id, read_revision(conn, revision_id))
        pending.extend(reference["revision_id"] for reference in record["metadata"].get("references", []) if "revision_id" in reference)
