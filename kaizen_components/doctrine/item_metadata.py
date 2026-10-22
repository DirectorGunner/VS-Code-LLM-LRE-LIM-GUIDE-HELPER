"""Typed authored item fields and derived structural assignment checks."""

from kaizen_components.language_text import word

import json
import re
from typing import NoReturn

from ..denials import KaizenDenied
from .bootstrap_template import ALL, BASELINE_STEMS
from .item_references import validate_references

TEXT = {
    "metadata": 'provide rule categories or definition semantic_key/category and only admitted item metadata; critical '
                'is ["all"] alone or a list of claude and agents, each once; status is draft or absent',
    "assignment": "choose a unique document display ID and position, or submit the complete affected mapping",
    "protection": "protected-path metadata belongs to machine rules and requires explicit path prefixes",
    "critical_targets": 'name in critical only output files its document targets: ["all"] only in a document whose '
                        'targets are ["all"]',
}

_OWNED_TEXT = TEXT
_DEFAULT_TEXT = TEXT.copy()
# The one value of the optional status field.
DRAFT = "draft"


def _text(reason):
    value = TEXT[reason]
    if TEXT is not _OWNED_TEXT or reason not in _DEFAULT_TEXT or value != _DEFAULT_TEXT[reason]:
        return value
    if reason == 'metadata':
        return word('runtime.manage.doctrine_authoring.item_metadata.metadata')
    if reason == 'assignment':
        return word('runtime.manage.doctrine_authoring.item_metadata.assignment')
    if reason == 'protection':
        return word('runtime.manage.doctrine_authoring.item_metadata.protection')
    if reason == 'critical_targets':
        return word('runtime.manage.doctrine_authoring.item_metadata.critical_targets')


def _deny(reason: str, **details) -> NoReturn:
    raise KaizenDenied("DENIED_RULE_ITEM_" + reason.upper(),
                       {**details, "required_action": _text(reason)}, exit_code=2)


def _critical_list(value) -> bool:
    """A nonempty list of distinct output stems, or ALL alone."""
    return (bool(value) and all(isinstance(item, str) for item in value) and len(set(value)) == len(value)
            and (value == [ALL] or (ALL not in value and set(value) <= set(BASELINE_STEMS))))


def in_force(metadata: dict) -> bool:
    """Whether a published item has effect: every item but one in draft, which stays in its document, marked, and
    renders into no instruction file, guidance or protection."""
    return metadata.get("status") != DRAFT


def critical_outputs(metadata: dict) -> tuple[str, ...]:
    """The output files a critical item renders into: its critical list, () for an item that is not critical or is in
    draft."""
    return tuple(metadata.get("critical", ())) if in_force(metadata) else ()


def validate_item_metadata(kind: str, metadata: object, *, scope: str, targets: tuple[str, ...] = (ALL,)) -> None:
    """Refuse item metadata outside the admitted fields. critical is the list of output files the item renders into,
    which stays within targets, the item's document targets, and is refused on machine scope. status, on either
    scope, is draft or absent."""
    if kind not in ("rule", "definition") or scope not in ("project", "machine"):
        _deny("metadata")
    common = {"references", "critical", "status"}
    required = {"categories"} if kind == "rule" else {"semantic_key", "category"}
    allowed = common | required | ({"protection"} if kind == "rule" else set())
    if type(metadata) is not dict or set(metadata) - allowed or not required <= metadata.keys():
        _deny("metadata")
    values = metadata["categories"] if kind == "rule" else [metadata["semantic_key"], metadata["category"]]
    if type(values) is not list or not values or any(not isinstance(value, str) or not value.strip()
                                                   or any(char in value for char in "\r\n\x00") for value in values):
        _deny("metadata")
    if kind == "rule" and len(values) != len(set(values)):
        _deny("metadata", field="categories")
    if "critical" in metadata:
        critical = metadata["critical"]
        if scope != "project" or type(critical) is not list or not _critical_list(critical):
            _deny("metadata", field="critical")
        if tuple(targets) != (ALL,) and (ALL in critical or not set(critical) <= set(targets)):
            _deny("critical_targets", critical=critical, targets=list(targets))
    if "status" in metadata and metadata["status"] != DRAFT:
        _deny("metadata", field="status")
    validate_references(metadata.get("references", []))
    if "protection" in metadata:
        protection = metadata["protection"]
        if scope != "machine" or type(protection) is not dict or set(protection) != {"kind", "prefixes"} \
                or protection["kind"] != "protected-path" or type(protection["prefixes"]) is not list \
                or not protection["prefixes"] or any(not isinstance(path, str) or not path.strip() or any(char in path for char in "\x00\r\n")
                                                      for path in protection["prefixes"]):
            _deny("protection")


def validate_assignments(conn, namespace_id: str, audience: str, pattern: str) -> None:
    """Check the final proposed layout, allowing an atomic rotation's intermediate collisions."""
    rows = conn.execute(
        "SELECT e.id,r.placement_json FROM doctrine_entity e JOIN doctrine_revision r "
        "ON r.id=COALESCE(e.draft_revision_id,e.published_revision_id) "
        "WHERE e.namespace_id=? AND e.audience=?", (namespace_id, audience))
    labels, positions = {}, {}
    for identity, serialized in rows:
        placement = json.loads(serialized)
        display = placement["display_id"]
        if len(display) > 128 or re.fullmatch(pattern, display) is None:
            _deny("assignment", entity_id=identity, display_id=display)
        label = placement["document_id"], display
        position = placement["document_id"], placement["order"]
        if label in labels or position in positions:
            _deny("assignment", entity_id=identity, conflicting_entity_id=labels.get(label, positions.get(position)))
        labels[label], positions[position] = identity, identity
