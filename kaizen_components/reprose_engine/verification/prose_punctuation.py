"""Detect newly unmatched prose closings without treating technical notation as prose."""

from __future__ import annotations

import re
from typing import Any

from ..markdown.code_detection import _cpp_statement_ranges
from ..markdown.inline_ranges import _inline_formula_ranges
from ..markdown.link_scanner import _link_data
from .cpp_patterns import (
    _CPP_PREFIXED_QUOTED_LITERAL_RE,
    _CPP_RAW_LITERAL_RE,
    _HTML_ENTITY_RE,
    _QUOTED_LITERAL_RE,
)
from .markdown_patterns import _AUTOLINK_RE, _HTML_CODE_ELEMENT_RE, _MARKDOWN_ESCAPE_RE, _RAW_HTML_CODE_RE
from .text_signature_spans import _verifier_inline_code_ranges


_ENDPOINT = r"[+-]?(?:\d+(?:\.\d*)?(?:[eE][+-]?\d+)?|\.\d+|∞|[A-Za-z_]\w*(?:::[A-Za-z_]\w*)*)"
_INTERVAL_RE = re.compile(rf"(?:\[[ \t]*{_ENDPOINT}[ \t]*,[ \t]*{_ENDPOINT}[ \t]*\)"
                          rf"|\([ \t]*{_ENDPOINT}[ \t]*,[ \t]*{_ENDPOINT}[ \t]*\])")
_ENUMERATOR_RE = re.compile(r"(?<!\w)(?:\d+|[A-Za-z]|[ivxlcdmIVXLCDM]{1,6})\)(?=[ \t]+\S)")


def _projection(value: str) -> tuple[str, list[dict[str, Any]], list[dict[str, Any]]]:
    characters = list(value)
    masked: list[dict[str, Any]] = []
    ambiguities: list[dict[str, Any]] = []

    def mask(start: int, end: int, kind: str) -> None:
        characters[start:end] = [char if char in "\r\n" else " " for char in value[start:end]]
        masked.append({"kind": kind, "start": start, "end": end})

    for start, end, width, _content in _verifier_inline_code_ranges(value):
        if end - start == width:
            ambiguities.append({"kind": "unclosed_inline_code", "start": start, "end": end})
        else:
            mask(start, end, "inline_code")
    for pattern, kind in (
        (_CPP_RAW_LITERAL_RE, "quoted_literal"),
        (_CPP_PREFIXED_QUOTED_LITERAL_RE, "quoted_literal"),
        (_QUOTED_LITERAL_RE, "quoted_literal"),
        (_HTML_CODE_ELEMENT_RE, "html_code"),
        (_RAW_HTML_CODE_RE, "html_syntax"),
        (_HTML_ENTITY_RE, "html_entity"),
        (_AUTOLINK_RE, "autolink"),
    ):
        for match in pattern.finditer("".join(characters)):
            start, end = match.span()
            mask(start, end, kind)
    current = "".join(characters)
    for start, end in _inline_formula_ranges(current):
        if end - start == 2 and current[start:end] in {"\\(", "\\["}:
            ambiguities.append({"kind": "unclosed_formula", "start": start, "end": end})
        else:
            mask(start, end, "formula")
    for match in _INTERVAL_RE.finditer("".join(characters)):
        mask(*match.span(), "half_open_interval")
    for link in _link_data("".join(characters)):
        if not link.complete:
            ambiguities.append({"kind": "unclosed_link", "start": link.start, "end": link.end})
            continue
        # A visible label can supply an opening matched by prose after the link.
        mask(link.start, link.label_start, "link_syntax")
        mask(link.label_end, link.end, "link_syntax")
    for start, end in _cpp_statement_ranges("".join(characters)):
        mask(start, end, "code_statement")
    for match in _MARKDOWN_ESCAPE_RE.finditer("".join(characters)):
        mask(*match.span(), "escape")
    current = "".join(characters)
    for match in re.finditer('"', current):
        ambiguities.append({"kind": "unclosed_quote", "start": match.start(), "end": match.end()})
    brackets: list[int] = []
    for offset, character in enumerate(current):
        if character == "[":
            brackets.append(offset)
        elif character == "]":
            if brackets:
                brackets.pop()
            else:
                ambiguities.append({"kind": "unmatched_square_bracket", "start": offset, "end": offset + 1})
    ambiguities.extend({"kind": "unmatched_square_bracket", "start": offset, "end": offset + 1}
                       for offset in brackets)
    return current, masked, ambiguities


def _balance(value: str, raw: str) -> dict[str, Any]:
    openings: list[int] = []
    closings: list[int] = []
    enumerators: list[dict[str, Any]] = []
    ambiguous: list[dict[str, Any]] = []
    labels = {match.end() - 1: match for match in _ENUMERATOR_RE.finditer(value)}
    for offset, character in enumerate(value):
        if character == "(":
            openings.append(offset)
        elif character == ")":
            if openings:
                openings.pop()
            elif offset in labels:
                marker = labels[offset]
                preceding = value[:marker.start()].rstrip()
                entry = {"start": marker.start(), "end": marker.end()}
                if not preceding or preceding[-1:] in {":", ";"}:
                    enumerators.append(entry)
                else:
                    ambiguous.append({"kind": "possible_enumerator", **entry})
            elif (offset > 0 and raw[offset - 1].isspace()
                  and offset + 1 < len(raw) and raw[offset + 1].isspace()):
                ambiguous.append({"kind": "possible_literal_closing", "start": offset, "end": offset + 1})
            else:
                closings.append(offset)
    return {"unclosed_openings": openings, "unmatched_closings": closings,
            "enumerators": enumerators, "ambiguities": ambiguous}


def prose_parenthesis_delta(source: str, candidate: str) -> dict[str, Any]:
    """Compare complete source-owned paragraph/cell strings, never isolated spans.

    Offsets are zero-based Python string positions in the corresponding raw
    unit, not encoded-byte offsets. Unassessed units do not prove punctuation
    correctness; unrelated fidelity checks must still run.
    """
    if type(source) is not str or type(candidate) is not str:
        raise TypeError("PROSE_PUNCTUATION_TEXT_REQUIRED")
    before, source_masks, source_ambiguities = _projection(source)
    after, candidate_masks, candidate_ambiguities = _projection(candidate)
    source_balance, candidate_balance = _balance(before, source), _balance(after, candidate)
    source_ambiguities.extend(source_balance["ambiguities"])
    candidate_ambiguities.extend(candidate_balance["ambiguities"])
    reason = "no_new_unmatched_closing"
    assessed = True
    if source_ambiguities:
        assessed, reason = False, "source_ambiguous_notation"
    elif source_balance["unclosed_openings"] or source_balance["unmatched_closings"]:
        assessed, reason = False, "source_unbalanced"
    elif candidate_ambiguities:
        assessed, reason = False, "candidate_ambiguous_notation"
    new_closings = list(candidate_balance["unmatched_closings"]) if assessed else []
    if new_closings:
        reason = "new_unmatched_closing"
    return {"assessed": assessed, "reason": reason, "blocking": bool(new_closings),
            "new_unmatched_closings": new_closings,
            "source": {**source_balance, "masked_ranges": source_masks, "ambiguities": source_ambiguities},
            "candidate": {**candidate_balance, "masked_ranges": candidate_masks, "ambiguities": candidate_ambiguities}}


__all__ = ["prose_parenthesis_delta"]
