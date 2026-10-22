"""Typed rule/definition creation and field-preserving edits from exact revisions."""

from typing import NoReturn

from kaizen_components.language_text import word

from ..db import write_tx
from ..denials import KaizenDenied
from .authoring_context import authoring_target
from .item_drafts import prepare_draft_write
from .item_metadata import validate_assignments, validate_item_metadata
from .item_overlap import overlap_findings
from .item_store import read_revision
from .portable_metadata import document_targets

TEXT = {
    "target": "select a document of the same kind and namespace as the item",
    "create": "create supplies a new item; use edit with an exact base revision for an existing item",
    "edit": "edit requires request_id, entity_id and expected_revision_id with only the fields to change",
}

_OWNED_TEXT = TEXT
_DEFAULT_TEXT = TEXT.copy()


def _text(reason):
    value = TEXT[reason]
    if TEXT is not _OWNED_TEXT or reason not in _DEFAULT_TEXT or value != _DEFAULT_TEXT[reason]:
        return value
    if reason == 'target':
        return word('runtime.manage.doctrine_authoring.item_authoring.target')
    if reason == 'create':
        return word('runtime.manage.doctrine_authoring.item_authoring.create')
    if reason == 'edit':
        return word('runtime.manage.doctrine_authoring.item_authoring.edit')


def _deny(reason: str) -> NoReturn:
    raise KaizenDenied("DENIED_RULE_AUTHORING_" + reason.upper(), {"required_action": _text(reason)}, exit_code=2)


def create_item(payload: dict, *, kind: str, document: dict, path: str, config, root) -> dict:
    authoring_target(root, config, path, document, kind)
    if type(payload) is not dict or payload.get("entity_id") is not None or payload.get("expected_revision_id") is not None:
        _deny("create")
    if type(payload.get("placement")) is not dict or payload["placement"].get("document_id") != document["document_id"]:
        _deny("target")
    validate_item_metadata(kind, payload.get("metadata"), scope=config.scope, targets=document_targets(document))
    prepared = prepare_draft_write(payload, kind=kind, namespace_id=config.namespace_id, audience=config.scope)

    def operation(conn, attempt):
        result = prepared(conn, attempt)
        validate_assignments(conn, config.namespace_id, config.scope, config.display_id_pattern)
        findings = overlap_findings(conn, result["revision"], min_percent=config.comparison_min_percent,
                                     min_words=config.comparison_min_words)
        return result | ({"findings": findings} if findings else {})

    return write_tx(operation)


def edit_item(payload: dict, *, kind: str, document: dict, path: str, config, root) -> dict:
    authoring_target(root, config, path, document, kind)
    fields = {"request_id", "entity_id", "expected_revision_id", "body", "term", "metadata", "placement"}
    if type(payload) is not dict or set(payload) - fields or not {
            "request_id", "entity_id", "expected_revision_id"} <= payload.keys():
        _deny("edit")
    if any(not isinstance(payload[key], str) or not payload[key].strip()
           for key in ("request_id", "entity_id", "expected_revision_id")):
        _deny("edit")

    def operation(conn, attempt):
        base = read_revision(conn, payload["expected_revision_id"])
        if base["entity_id"] != payload["entity_id"] or base["kind"] != kind or \
                base["namespace_id"] != config.namespace_id or base["audience"] != config.scope:
            _deny("target")
        supplied = {key: base[key] for key in ("body", "term", "metadata", "placement")} | payload
        if type(supplied["placement"]) is not dict or supplied["placement"].get("document_id") != document["document_id"]:
            _deny("target")
        validate_item_metadata(kind, supplied["metadata"], scope=config.scope, targets=document_targets(document))
        result = prepare_draft_write(supplied, kind=kind, namespace_id=config.namespace_id,
                                      audience=config.scope)(conn, attempt)
        validate_assignments(conn, config.namespace_id, config.scope, config.display_id_pattern)
        findings = overlap_findings(conn, result["revision"], min_percent=config.comparison_min_percent,
                                     min_words=config.comparison_min_words)
        return result | ({"findings": findings} if findings else {})

    return write_tx(operation)
