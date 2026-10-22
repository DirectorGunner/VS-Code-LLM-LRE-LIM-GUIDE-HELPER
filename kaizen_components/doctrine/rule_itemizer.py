"""Rule itemization: Markdown packets, applied setup entries, and framework rules.

KAIZEN_SYSTEM.md contributes KS-0..KS-5: the rule sentence that opens each of its six ordered
framework sections; the rest of the human prose is excluded. SETUP.md contributes the applied
INS-## rule set. CLAUDE.md/AGENTS.md are never parsed. Import-time pure: `itemizer` reads each
document and passes the text in.
"""

from __future__ import annotations

from kaizen_components import message_display as display
from kaizen_components.denial_display import attach_denial

import re
from typing import Any

from ..denials import KaizenDenied
from .item_parsing import (
    _ANCHOR_TAG_RE,
    _CLASS_ATTR_RE,
    _ID_ATTR_RE,
    _LI_ELEMENT_RE,
    _STATUS_NAME_RE,
    _attribute_value,
    _definition_references,
    _flatten,
    _own_text_sha256,
    _review_status,
)
from .vocabulary import normalize_categories
from .markdown_records import parse_records
from .document_metadata import invalid


# The setup adapter retains its exact list-item grammar and family coverage check.
# Markdown packet identities are validated by markdown_records.
_RULE_ID_PATTERN = r"(?:(?:EXT|FLT|KAI|SKILL)-\d{3}|INS-\d{2})"

_ANCHOR_RE = re.compile(
    rf'<li id="(?P<id>{_RULE_ID_PATTERN})"(?P<attrs>[^>]*)>\s*'
    rf'<a class="rule-id"[^>]*>(?P=id)</a>\s*(?P<body>.*?)</li>',
    re.DOTALL,
)

_CATEGORIES_ATTR_RE = re.compile(r'\sdata-categories="(?P<values>[^"]*)"(?=\s|$)')
_CATEGORIES_NAME_RE = re.compile(r"\bdata-categories\b", re.IGNORECASE)

_KS_HEADING_RE = re.compile(r"^## (?P<number>\d+)\. (?P<title>.+?)\s*$", re.MULTILINE)
# A first paragraph that opens a block rather than a sentence: a list or numbered item, a fence,
# a table row, a heading, or a quote.
_KS_BLOCK_OPENER_RE = re.compile(r"(?:[-*+]|\d+\.)\s|```|\||#|>")

# The exact number of numbered sections the framework document carries: one framework briefing
# and the five SAVMI layers. This is an equality the ingestion asserts, never a cap on the
# framework. A document with more or fewer numbered sections is refused rather than trimmed.
_REQUIRED_KS_SECTION_COUNT = 6


def _projection_denial(code, fields, *, exit_code):
    action = fields["required_action"]
    canonical = action.canonical if isinstance(action, display.Message) else action
    return attach_denial(KaizenDenied(code, {**fields, "required_action": canonical}, exit_code=exit_code),
                         required_action=action)


def _rule_categories(attrs: str | dict, *, rule_id: str, source_doc: str) -> str:
    if isinstance(attrs, dict):
        raw = attrs.get("data-categories")
        values = None if raw is None else raw.split(",")
        if values is not None and any(not value.strip() for value in values):
            invalid(source_doc, display.text('core.manage.projection_messages.rules.category_names'))
        return normalize_categories(values)
    matches = tuple(_CATEGORIES_ATTR_RE.finditer(attrs))
    names = tuple(_CATEGORIES_NAME_RE.finditer(attrs))
    if len(names) > 1 or len(matches) != len(names):
        raise _projection_denial(
            "DENIED_DOCTRINE_CATEGORIES_INVALID",
            {
                "rule_id": rule_id,
                "source_doc": source_doc,
                "required_action": (
                    display.text('core.manage.projection_messages.rules.category_attribute')
                ),
            },
            exit_code=2,
        )
    values = None
    if matches:
        values = matches[0].group("values").split(",")
        if any(not value.strip() for value in values):
            raise _projection_denial(
                "DENIED_DOCTRINE_CATEGORIES_INVALID",
                {
                    "rule_id": rule_id,
                    "source_doc": source_doc,
                    "required_action": (
                        display.text('core.manage.projection_messages.rules.category_empty')
                    ),
                },
                exit_code=2,
            )
    return normalize_categories(values)


def _coverage_ids(text: str, family: str) -> tuple[list[str], list[str]]:
    """Return family-looking list-item ids and rule-id link texts, including malformed ones."""
    prefix = f"{family}-"
    declared: list[str] = []
    linked: list[str] = []
    for item in _LI_ELEMENT_RE.finditer(text):
        id_matches = tuple(_ID_ATTR_RE.finditer(item.group("attrs")))
        if not id_matches:
            continue
        item_ids = [_attribute_value(match).strip() for match in id_matches]
        item_links: list[str] = []
        anchor = _ANCHOR_TAG_RE.match(item.group("body"))
        if anchor is not None:
            classes = tuple(_CLASS_ATTR_RE.finditer(anchor.group("attrs")))
            if any(
                "rule-id" in _attribute_value(match).lower().split() for match in classes
            ):
                item_links.append(_flatten(anchor.group("body")))
        if not any(
            value.upper().startswith(prefix) for value in (*item_ids, *item_links)
        ):
            continue
        declared.extend(item_ids)
        linked.extend(item_links)
    return declared, linked


def _parse_rule_doc(
    family: str, text: str, source_doc: str
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    if (family, source_doc) != ("INS", "setup/SETUP.md"):
        return _parse_markdown_rules(family, text, source_doc)
    rows: list[dict[str, Any]] = []
    findings: list[dict[str, Any]] = []
    seen: set[str] = set()
    declared, linked = _coverage_ids(text, family)
    parsed = [
        match.group("id")
        for match in _ANCHOR_RE.finditer(text)
        if match.group("id").split("-", 1)[0] == family
    ]
    if declared != parsed or linked != parsed:
        raise _projection_denial(
            "DENIED_DOCTRINE_ANCHOR_COVERAGE",
            {
                "family": family,
                "source_doc": source_doc,
                "declared": declared,
                "linked": linked,
                "parsed": parsed,
                "required_action": (
                    display.text('core.manage.projection_messages.rules.coverage')
                ),
            },
            exit_code=2,
        )
    for match in _ANCHOR_RE.finditer(text):
        rule_id = match.group("id")
        anchor_family = rule_id.split("-", 1)[0]
        if anchor_family != family:
            findings.append({
                "kind": "parse-anomaly",
                "rule_id": rule_id,
                "source_doc": source_doc,
                "detail": f"anchor family {anchor_family} inside the {family} document",
            })
            continue
        if rule_id in seen:
            findings.append({
                "kind": "parse-anomaly",
                "rule_id": rule_id,
                "source_doc": source_doc,
                "detail": "duplicate rule anchor",
            })
            continue
        seen.add(rule_id)
        body = _flatten(match.group("body"))
        if not body:
            findings.append({
                "kind": "parse-anomaly",
                "rule_id": rule_id,
                "source_doc": source_doc,
                "detail": "empty rule body",
            })
            continue
        status = _review_status(
            family,
            match.group("attrs"),
            _own_text_sha256(body),
            item_id=rule_id,
            source_doc=source_doc,
            findings=findings,
        )
        rows.append({
            "id": rule_id,
            "family": family,
            "categories": _rule_categories(
                match.group("attrs"), rule_id=rule_id, source_doc=source_doc
            ),
            "rule_text": body,
            "definition_ids": (
                _definition_references(body, owner_id=rule_id, source_doc=source_doc)
                if family in {"EXT", "FLT", "KAI"}
                else ()
            ),
            "status": status,
            "source_doc": source_doc,
            "source_anchor": rule_id,
        })
    return rows, findings


def _parse_markdown_rules(family: str, text: str, source_doc: str) -> tuple[list, list]:
    rows, findings = [], []
    for record in parse_records(text, source_doc, "rule"):
        metadata, body = record.metadata, record.body
        rule_id = metadata["id"]
        if rule_id.split("-")[0] != family:
            invalid(source_doc, display.text('core.manage.projection_messages.rules.family'))
        rows.append({
            "id": rule_id, "family": family,
            "categories": _rule_categories(metadata, rule_id=rule_id, source_doc=source_doc),
            "rule_text": body,
            "definition_ids": (_definition_references(body, owner_id=rule_id, source_doc=source_doc)
                               if family in {"EXT", "FLT", "KAI"} else ()),
            "status": _review_status(family, metadata, _own_text_sha256(body),
                                     item_id=rule_id, source_doc=source_doc, findings=findings),
            "source_doc": source_doc, "source_anchor": rule_id,
        })
    return rows, findings


def _first_paragraph(section: str) -> str:
    """The first paragraph of a framework section with its lines joined by single spaces; empty
    when the section holds none."""
    lines: list[str] = []
    for line in section.splitlines():
        stripped = line.strip()
        if stripped:
            lines.append(stripped)
        elif lines:
            break
    return " ".join(lines)


def _parse_ks(text: str, source_doc: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Extract the rule sentence that opens each of the six framework sections as KS-0..KS-5."""
    rows: list[dict[str, Any]] = []
    findings: list[dict[str, Any]] = []
    headings = list(_KS_HEADING_RE.finditer(text))
    numbers = [int(match.group("number")) for match in headings]
    expected = list(range(1, _REQUIRED_KS_SECTION_COUNT + 1))
    if numbers != expected:
        raise _projection_denial(
            "DENIED_DOCTRINE_KS_COVERAGE",
            {
                "source_doc": source_doc,
                "declared_sections": numbers,
                "expected_sections": expected,
                "required_action": (
                    display.text('core.manage.projection_messages.rules.sections')
                ),
            },
            exit_code=2,
        )
    for index, match in enumerate(headings):
        number = int(match.group("number"))
        end = headings[index + 1].start() if index + 1 < len(headings) else len(text)
        rule_text = _first_paragraph(text[match.end():end])
        expected_id = f"KS-{number - 1}"
        if not rule_text or _KS_BLOCK_OPENER_RE.match(rule_text):
            raise _projection_denial(
                "DENIED_DOCTRINE_KS_COVERAGE",
                {
                    "source_doc": source_doc,
                    "rule_id": expected_id,
                    "section": match.group("title"),
                    "first_paragraph": rule_text,
                    "required_action": (
                        display.text('core.manage.projection_messages.rules.paragraph', title=display.capture(match.group('title')))
                    ),
                },
                exit_code=2,
            )
        if _STATUS_NAME_RE.search(rule_text):
            findings.append({
                "kind": "parse-anomaly",
                "rule_id": expected_id,
                "source_doc": source_doc,
                "detail": (
                    "status token attempted on a KS entry; KS entries are unconditionally "
                    "approved and may never carry a status flag"
                ),
            })
        rows.append({
            "id": expected_id,
            "family": "KS",
            "categories": normalize_categories(None),
            "rule_text": rule_text,
            "definition_ids": (),
            "status": "approved",
            "source_doc": source_doc,
            "source_anchor": match.group("title"),
        })
    return rows, findings
