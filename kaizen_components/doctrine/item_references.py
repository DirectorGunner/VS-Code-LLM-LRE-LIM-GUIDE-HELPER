"""Resolve explicit item identities against selected published heads without number inference."""

from kaizen_components.language_text import word

import re
from typing import NoReturn

from ..denials import KaizenDenied
from .portable_metadata import IDENTITY

TEXT = {
    "shape": "reference entries require entity_id and an optional exact revision_id/revision_sha256 pair",
    "target": "publish or select the named target entity; a reused display number cannot replace it",
    "revision": "select a historical revision belonging to the named target with its matching checksum",
    "namespace": "references must stay within their declared project or machine namespace",
    "cycle": "revise the named definition references to remove the dependency cycle",
}

_OWNED_TEXT = TEXT
_DEFAULT_TEXT = TEXT.copy()


def _text(reason):
    value = TEXT[reason]
    if TEXT is not _OWNED_TEXT or reason not in _DEFAULT_TEXT or value != _DEFAULT_TEXT[reason]:
        return value
    if reason == 'shape':
        return word('runtime.manage.doctrine_authoring.item_references.shape')
    if reason == 'target':
        return word('runtime.manage.doctrine_authoring.item_references.target')
    if reason == 'revision':
        return word('runtime.manage.doctrine_authoring.item_references.revision')
    if reason == 'namespace':
        return word('runtime.manage.doctrine_authoring.item_references.namespace')
    if reason == 'cycle':
        return word('runtime.manage.doctrine_authoring.item_references.cycle')


def _deny(reason: str, **details) -> NoReturn:
    raise KaizenDenied("DENIED_RULE_REFERENCE_" + reason.upper(),
                       {**details, "required_action": _text(reason)}, exit_code=2)


def validate_references(references: list) -> None:
    if type(references) is not list:
        _deny("shape")
    for reference in references:
        if type(reference) is not dict or set(reference) not in (
                {"entity_id"}, {"entity_id", "revision_id", "revision_sha256"}):
            _deny("shape")
        entity = reference["entity_id"]
        if not isinstance(entity, str) or IDENTITY.fullmatch(entity) is None:
            _deny("shape")
        if "revision_id" in reference and any(not isinstance(reference[key], str) or not reference[key]
                                               for key in ("revision_id", "revision_sha256")):
            _deny("shape")
        if "revision_sha256" in reference and re.fullmatch(r"[0-9a-f]{64}", reference["revision_sha256"]) is None:
            _deny("shape")


def resolve_references(owner: dict, references: list, revisions: dict, published_heads: dict) -> list[dict]:
    validate_references(references)
    resolved = []
    for order, reference in enumerate(references, 1):
        identity = reference["entity_id"]
        revision_id = reference.get("revision_id", published_heads.get(identity))
        target = revisions.get(revision_id)
        if target is None:
            _deny("revision" if "revision_id" in reference else "target", entity_id=identity)
        if target["entity_id"] != identity or ("revision_sha256" in reference and
                                                reference["revision_sha256"] != target["revision_sha256"]):
            _deny("revision", entity_id=identity, revision_id=revision_id)
        if (owner["namespace_id"], owner["audience"]) != (target["namespace_id"], target["audience"]):
            _deny("namespace", entity_id=identity)
        resolved.append({"reference_order": order, "entity_id": identity, "revision_id": revision_id,
                         "revision_sha256": target["revision_sha256"],
                         "display_id": target["placement"]["display_id"]})
    return resolved


def verify_reference_graph(revisions: dict, published_heads: dict) -> dict[str, list[dict]]:
    """Visit exact revision nodes, including pinned history; current number labels are presentation."""
    resolved, completed, active = {}, set(), set()
    for identity, root_id in published_heads.items():
        if root_id not in revisions or revisions[root_id]["entity_id"] != identity:
            _deny("target", entity_id=identity)
        stack = [(root_id, False)]
        while stack:
            revision_id, leaving = stack.pop()
            if leaving:
                active.remove(revision_id)
                completed.add(revision_id)
                continue
            if revision_id in completed:
                continue
            if revision_id in active:
                _deny("cycle", revision_ids=sorted(active | {revision_id}))
            owner = revisions[revision_id]
            edges = resolve_references(owner, owner["metadata"].get("references", []), revisions, published_heads)
            resolved[revision_id] = edges
            active.add(revision_id)
            stack.append((revision_id, True))
            if owner["kind"] == "definition":
                stack.extend((edge["revision_id"], False) for edge in reversed(edges)
                             if revisions[edge["revision_id"]]["kind"] == "definition")
    return resolved
