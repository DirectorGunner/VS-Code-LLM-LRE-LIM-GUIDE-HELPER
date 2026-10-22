"""Atomic item placement revisions preserve identities, authored bytes and references."""

from typing import NoReturn

from kaizen_components.language_text import word

from ..db import write_tx
from ..denials import KaizenDenied
from .authoring_context import authoring_target
from .authored_hashes import envelope_sha256
from .item_drafts import prepare_draft_write
from .item_metadata import validate_assignments
from .item_store import read_revision

TEXT = {
    "shape": "supply a request_id and unique assignments with exact expected revisions for number, order or move",
    "target": "supply the current source and destination document declarations of the selected noun",
    "complete": "order and move require the complete affected documents and final dense item positions",
    "stale": "return current item revisions and resubmit the complete mapping",
}

_OWNED_TEXT = TEXT
_DEFAULT_TEXT = TEXT.copy()


def _text(reason):
    value = TEXT[reason]
    if TEXT is not _OWNED_TEXT or reason not in _DEFAULT_TEXT or value != _DEFAULT_TEXT[reason]:
        return value
    if reason == 'shape':
        return word('runtime.manage.doctrine_authoring.item_layout.shape')
    if reason == 'target':
        return word('runtime.manage.doctrine_authoring.item_layout.target')
    if reason == 'complete':
        return word('runtime.manage.doctrine_authoring.item_layout.complete')
    if reason == 'stale':
        return word('runtime.manage.doctrine_authoring.item_layout.stale')


def _deny(reason: str, **details) -> NoReturn:
    raise KaizenDenied("DENIED_RULE_LAYOUT_" + reason.upper(),
                       {**details, "required_action": _text(reason)}, exit_code=2)


def _assignments(payload, mode):
    changes = {"number": {"display_id"}, "order": {"order"}, "move": {"document_id", "display_id", "order"}}
    if mode not in changes or type(payload) is not dict or set(payload) != {"request_id", "assignments"}:
        _deny("shape")
    if not isinstance(payload["request_id"], str) or not payload["request_id"].strip() or \
            type(payload["assignments"]) is not list or not payload["assignments"]:
        _deny("shape")
    seen = set()
    for assignment in payload["assignments"]:
        if type(assignment) is not dict or set(assignment) != {"entity_id", "expected_revision_id"} | changes[mode]:
            _deny("shape")
        if any(not isinstance(assignment[key], str) or not assignment[key].strip()
               for key in assignment if key != "order"):
            _deny("shape")
        if "order" in assignment and (type(assignment["order"]) is not int or assignment["order"] < 1):
            _deny("shape")
        if assignment["entity_id"] in seen:
            _deny("shape")
        seen.add(assignment["entity_id"])
    return changes[mode]


def change_layout(payload: dict, *, mode: str, kind: str, documents: dict, root, config) -> dict:
    changes = _assignments(payload, mode)
    if type(documents) is not dict:
        _deny("target")
    for identity, document in documents.items():
        if type(document) is not dict or set(document) != {"path", "metadata"}:
            _deny("target")
        metadata = authoring_target(root, config, document["path"], document["metadata"], kind)
        if identity != metadata["document_id"]:
            _deny("target")
    # Derived child request IDs bind the whole mapping, so no partial retry can change it.
    mapping_hash = envelope_sha256({"mode": mode, "assignments": payload["assignments"]})

    def operation(conn, attempt):
        planned, affected, identities, replayed = [], set(), set(), []
        for index, assignment in enumerate(payload["assignments"]):
            base = read_revision(conn, assignment["expected_revision_id"])
            if (base["entity_id"], base["kind"], base["namespace_id"], base["audience"]) != (
                    assignment["entity_id"], kind, config.namespace_id, config.scope):
                _deny("target")
            placement = base["placement"] | {key: assignment[key] for key in changes}
            source, destination = base["placement"]["document_id"], placement["document_id"]
            if source not in documents or destination not in documents:
                _deny("target")
            affected.update((source, destination))
            identities.add(base["entity_id"])
            request = payload["request_id"] if index == 0 else payload["request_id"] + "/" + base["entity_id"]
            replayed.append(conn.execute("SELECT revision_id FROM doctrine_draft_request WHERE request_id=?", (request,))
                            .fetchone() is not None)
            values = {key: base[key] for key in ("body", "term", "metadata")}
            values |= {"request_id": request, "entity_id": base["entity_id"],
                       "expected_revision_id": base["id"], "placement": placement}
            planned.append((values, mapping_hash))
        if any(replayed) and not all(replayed):
            _deny("stale")
        if mode in ("order", "move"):
            _complete(conn, config, affected, identities, planned)
        results = []
        for values, checksum in planned:
            # The immutable request checksum binds the batch without changing authored metadata.
            prepared = prepare_draft_write(values, kind=kind, namespace_id=config.namespace_id,
                                           audience=config.scope, operation_sha256=checksum)
            results.append(prepared(conn, attempt))
        validate_assignments(conn, config.namespace_id, config.scope, config.display_id_pattern)
        return {"status": "OK", "revisions": [result["revision"] for result in results], "replayed": all(replayed)}

    return write_tx(operation)


def _complete(conn, config, affected, identities, planned):
    rows = conn.execute("SELECT e.id,r.id FROM doctrine_entity e JOIN doctrine_revision r "
                        "ON r.id=COALESCE(e.draft_revision_id,e.published_revision_id) "
                        "WHERE e.namespace_id=? AND e.audience=?", (config.namespace_id, config.scope))
    current = {identity for identity, revision in rows if read_revision(conn, revision)["placement"]["document_id"] in affected}
    if current != identities:
        _deny("complete")
    positions = {document: [] for document in affected}
    for values, _ in planned:
        positions[values["placement"]["document_id"]].append(values["placement"]["order"])
    if any(sorted(values) != list(range(1, len(values) + 1)) for values in positions.values()):
        _deny("complete")
