"""Definition itemization: the canonical definition entries of the definition documents,
their identity rules, and the reference graph they form.

A definition states meaning and never states behavior, so a normative token inside one is refused.
References between definitions must stay acyclic because each definition's semantic hash folds in
the hashes of everything it cites, which is what lets a rule's effective hash move when a term it
depends on is reworded. Import-time pure: `itemizer` reads each document and passes the text in.
"""

from __future__ import annotations

from kaizen_components import message_display as display
from kaizen_components.denial_display import attach_denial

import re
from typing import Any

from ..denials import KaizenDenied
from ..hashing import utc_text_hash
from .item_parsing import _definition_references, _own_text_sha256, _review_status
from .markdown_records import parse_records
from .vocabulary import normalize_categories


_NORMATIVE_DEFINITION_RE = re.compile(r"\b(?:MUST|SHOULD|MAY)\b")
_SEMANTIC_KEY_RE = re.compile(r"^[a-z][a-z0-9]*(?:[._-][a-z0-9]+)*$")
_DEFINITION_CATEGORY_RE = re.compile(r"^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$")


def _projection_denial(code, fields, *, exit_code):
    action = fields["required_action"]
    canonical = action.canonical if isinstance(action, display.Message) else action
    return attach_denial(KaizenDenied(code, {**fields, "required_action": canonical}, exit_code=exit_code),
                         required_action=action)


def _parse_definition_doc(
    text: str, source_doc: str, findings: list[dict[str, Any]] | None = None
) -> list[dict[str, Any]]:
    """Parse canonical neutral DIC entries and reject ambiguous identity or meaning."""
    findings = findings if findings is not None else []
    rows: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    seen_keys: dict[str, str] = {}
    seen_terms: dict[str, str] = {}
    for record in parse_records(text, source_doc, "definition"):
        metadata = record.metadata
        definition_id = metadata["id"]
        semantic_key = metadata["data-semantic-key"].strip()
        category = metadata["data-category"].strip()
        term, category_label, definition_text = record.term, record.category_label, record.body
        normalized_term = term.casefold()
        duplicate: tuple[str, str] | None = None
        if definition_id in seen_ids:
            duplicate = ("id", definition_id)
        elif semantic_key in seen_keys:
            duplicate = ("semantic_key", semantic_key)
        elif normalized_term in seen_terms:
            duplicate = ("term", term)
        if duplicate is not None:
            raise _projection_denial(
                "DENIED_DOCTRINE_DEFINITION_DUPLICATE",
                {
                    "source_doc": source_doc,
                    "field": duplicate[0],
                    "value": duplicate[1],
                    "definition_id": definition_id,
                    "required_action": display.text('core.manage.projection_messages.definition.duplicate'),
                },
                exit_code=2,
            )
        if not _SEMANTIC_KEY_RE.fullmatch(semantic_key):
            raise _projection_denial(
                "DENIED_DOCTRINE_DEFINITION_ATTRIBUTE",
                {
                    "definition_id": definition_id,
                    "source_doc": source_doc,
                    "attribute": "data-semantic-key",
                    "value": semantic_key,
                    "required_action": display.text('core.manage.projection_messages.definition.key'),
                },
                exit_code=2,
            )
        if not _DEFINITION_CATEGORY_RE.fullmatch(category):
            raise _projection_denial(
                "DENIED_DOCTRINE_DEFINITION_ATTRIBUTE",
                {
                    "definition_id": definition_id,
                    "source_doc": source_doc,
                    "attribute": "data-category",
                    "value": category,
                    "required_action": display.text('core.manage.projection_messages.definition.category'),
                },
                exit_code=2,
            )
        if category_label != category:
            raise _projection_denial(
                "DENIED_DOCTRINE_DEFINITION_ATTRIBUTE",
                {
                    "definition_id": definition_id,
                    "source_doc": source_doc,
                    "attribute": "definition-category",
                    "value": category_label,
                    "expected": category,
                    "required_action": (
                        display.text('core.manage.projection_messages.definition.category_match')
                    ),
                },
                exit_code=2,
            )
        if not term or not definition_text:
            raise _projection_denial(
                "DENIED_DOCTRINE_DEFINITION_EMPTY",
                {
                    "definition_id": definition_id,
                    "source_doc": source_doc,
                    "required_action": display.text('core.manage.projection_messages.definition.empty'),
                },
                exit_code=2,
            )
        normative = _NORMATIVE_DEFINITION_RE.search(definition_text)
        if normative is not None:
            raise _projection_denial(
                "DENIED_DOCTRINE_DEFINITION_NORMATIVE",
                {
                    "definition_id": definition_id,
                    "source_doc": source_doc,
                    "token": normative.group(0),
                    "required_action": (
                        display.text('core.manage.projection_messages.definition.normative')
                    ),
                },
                exit_code=2,
            )
        seen_ids.add(definition_id)
        seen_keys[semantic_key] = definition_id
        seen_terms[normalized_term] = definition_id
        status = _review_status(
            "DIC",
            metadata,
            _own_text_sha256(f"{term}\n{definition_text}"),
            item_id=definition_id,
            source_doc=source_doc,
            findings=findings,
        )
        rows.append(
            {
                "id": definition_id,
                "semantic_key": semantic_key,
                "term": term,
                "category": category,
                "definition_text": definition_text,
                "definition_ids": _definition_references(
                    definition_text,
                    owner_id=definition_id,
                    source_doc=source_doc,
                ),
                "status": status,
                "source_doc": source_doc,
                "source_anchor": definition_id,
            }
        )
    if not rows:
        raise _projection_denial(
            "DENIED_DOCTRINE_DEFINITION_EMPTY",
            {
                "source_doc": source_doc,
                "required_action": display.text('core.manage.projection_messages.definition.entries'),
            },
            exit_code=2,
        )
    return rows


def _validate_and_hash_definitions(
    definitions: list[dict[str, Any]],
    rules: list[dict[str, Any]],
) -> None:
    """Resolve every definition reference, reject cycles, and attach deterministic hashes in place."""
    by_id = {row["id"]: row for row in definitions}
    for owner_kind, owner_rows in (("definition", definitions), ("rule", rules)):
        for row in owner_rows:
            for definition_id in row.get("definition_ids", ()):
                if definition_id not in by_id:
                    raise _projection_denial(
                        "DENIED_DOCTRINE_DEFINITION_REFERENCE",
                        {
                            "owner_kind": owner_kind,
                            "owner_id": row["id"],
                            "source_doc": row["source_doc"],
                            "definition_id": definition_id,
                            "reason": "dangling-definition-reference",
                            "required_action": (
                                display.text('core.manage.projection_messages.definition.reference')
                            ),
                        },
                        exit_code=2,
                    )

    visiting: list[str] = []
    semantic_hashes: dict[str, str] = {}

    def semantic_hash(definition_id: str) -> str:
        if definition_id in semantic_hashes:
            return semantic_hashes[definition_id]
        if definition_id in visiting:
            start = visiting.index(definition_id)
            cycle = (*visiting[start:], definition_id)
            raise _projection_denial(
                "DENIED_DOCTRINE_DEFINITION_CYCLE",
                {
                    "cycle": list(cycle),
                    "required_action": display.text('core.manage.projection_messages.definition.cycle'),
                },
                exit_code=2,
            )
        visiting.append(definition_id)
        row = by_id[definition_id]
        dependency_hashes = [semantic_hash(ref) for ref in row["definition_ids"]]
        visiting.pop()
        row["content_hash"] = utc_text_hash(
            {
                "id": row["id"],
                "semantic_key": row["semantic_key"],
                "term": row["term"],
                "category": row["category"],
                "definition_text": row["definition_text"],
                "definition_ids": list(row["definition_ids"]),
            }
        )
        result = utc_text_hash(
            {
                "semantic_key": row["semantic_key"],
                "term": row["term"],
                "category": row["category"],
                "definition_text": row["definition_text"],
                "referenced_definition_semantic_hashes": dependency_hashes,
            }
        )
        row["semantic_hash"] = result
        semantic_hashes[definition_id] = result
        return result

    for row in definitions:
        semantic_hash(row["id"])

    for row in rules:
        categories = row.get("categories", normalize_categories(None))
        intrinsic = utc_text_hash(
            {
                "id": row["id"],
                "family": row["family"],
                "categories": categories,
                "rule_text": row["rule_text"],
            }
        )
        row["content_hash"] = intrinsic
        row["effective_semantic_hash"] = utc_text_hash(
            {
                "content_hash": intrinsic,
                "referenced_definition_semantic_hashes": [
                    semantic_hashes[definition_id]
                    for definition_id in row.get("definition_ids", ())
                ],
            }
        )
