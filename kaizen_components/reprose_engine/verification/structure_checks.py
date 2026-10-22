"""Report structural drift in headings, links, emphasis, fences, breaks, and table pipes."""

from __future__ import annotations

import re
from typing import Any
from .cpp_patterns import _HTML_ENTITY_RE
from .markdown_patterns import (
    _BLOCKQUOTE_RE,
    _FENCE_OPEN_RE,
    _HEADING_RE,
    _INDENTED_CODE_RE,
    _MARKDOWN_ESCAPE_RE,
    _RAW_HTML_CODE_RE,
    _REFERENCE_DEFINITION_RE,
    _SETEXT_RE,
    _TABLE_DELIMITER_RE,
    _THEMATIC_BREAK_RE,
)
from .owned_ranges import _shared_table_cell_ranges
from .text_signature_spans import _matching_markdown_bracket, _matching_parenthesis, _verifier_inline_code_ranges
from .unicode_security import _is_escaped_character, _unescaped_pipe_count
from .verdicts import Finding, _finding


def _structure_findings(
    source: str,
    candidate: str,
    *,
    span_id: str | None = None,
) -> list[Finding]:
    source_structure = _structure_signature(source)
    candidate_structure = _structure_signature(candidate)
    findings: list[Finding] = []
    labels = {
        "heading": ("MD_HEADING_DRIFT", "Markdown heading structure changed."),
        "blockquote": (
            "MD_BLOCKQUOTE_DRIFT",
            "Markdown blockquote structure changed.",
        ),
        "fence": ("MD_FENCE_DRIFT", "Markdown fence structure changed."),
        "table": ("MD_TABLE_DRIFT", "Markdown table geometry changed."),
        "emphasis": ("MD_EMPHASIS_DRIFT", "Markdown emphasis structure changed."),
        "escape": ("MD_ESCAPE_DRIFT", "Markdown escape structure changed."),
        "hard_break": ("MD_HARD_BREAK_DRIFT", "Markdown hard-break structure changed."),
        "indented_code": ("MD_INDENTED_CODE_DRIFT", "Indented-code structure changed."),
        "reference": ("MD_REFERENCE_LINK_DRIFT", "Markdown reference-link structure changed."),
        "reference_definition": (
            "MD_REFERENCE_DEFINITION_DRIFT",
            "Markdown reference-definition structure changed.",
        ),
        "thematic": ("MD_THEMATIC_BREAK_DRIFT", "Markdown thematic-break structure changed."),
        "setext": ("MD_SETEXT_DRIFT", "Markdown setext-heading structure changed."),
        "raw_html": ("MD_RAW_HTML_DRIFT", "Raw HTML structure changed."),
        "entity": ("MD_ENTITY_DRIFT", "Markdown/HTML entity structure changed."),
    }
    for kind, (code, message) in labels.items():
        before = [event for event in source_structure if event[1] == kind]
        after = [event for event in candidate_structure if event[1] == kind]
        if before != after:
            findings.append(
                _finding(
                    "MD",
                    code,
                    message,
                    span_id=span_id,
                    source=before,
                    candidate=after,
                )
            )
    return findings


def _structure_signature(text: str) -> tuple[tuple[Any, ...], ...]:
    events: list[tuple[Any, ...]] = []
    in_fence: tuple[str, int] | None = None
    for line_index, line_with_ending in enumerate(text.splitlines(keepends=True)):
        line = line_with_ending.rstrip("\r\n")
        if in_fence is not None:
            character, minimum = in_fence
            close = re.match(
                rf"^ {{0,3}}({re.escape(character)}{{{minimum},}})[ \t]*$", line
            )
            if close:
                events.append((line_index, "fence", "close", character, len(close.group(1))))
                in_fence = None
            continue
        opening = _FENCE_OPEN_RE.match(line)
        if opening:
            marker = opening.group(2)
            events.append((line_index, "fence", "open", marker[0], len(marker)))
            in_fence = (marker[0], len(marker))
            continue
        if _INDENTED_CODE_RE.match(line):
            prefix = "\t" if line.startswith("\t") else len(line) - len(line.lstrip(" "))
            events.append((line_index, "indented_code", prefix))
        heading = _HEADING_RE.match(line)
        if heading:
            events.append((line_index, "heading", len(heading.group(1))))
        quote = _BLOCKQUOTE_RE.match(line)
        if quote:
            events.append((line_index, "blockquote", quote.group(1).count(">")))
        definition = _REFERENCE_DEFINITION_RE.match(line)
        if definition:
            target = definition.group(2) or definition.group(3) or ""
            events.append(
                (line_index, "reference_definition", definition.group(1), target)
            )
        for kind, raw in _link_syntax_signature(line):
            events.append((line_index, "reference", kind, raw))
        if _THEMATIC_BREAK_RE.fullmatch(line):
            events.append((line_index, "thematic", line.strip()))
        if _SETEXT_RE.fullmatch(line):
            events.append((line_index, "setext", line.strip()))
        html_tokens = tuple(match.group(0) for match in _RAW_HTML_CODE_RE.finditer(line))
        if html_tokens:
            events.append((line_index, "raw_html", html_tokens))
        entities = tuple(match.group(0) for match in _HTML_ENTITY_RE.finditer(line))
        if entities:
            events.append((line_index, "entity", entities))
        emphasis = _emphasis_markers(line)
        if emphasis:
            events.append((line_index, "emphasis", emphasis))
        escapes = tuple(match.group(0) for match in _MARKDOWN_ESCAPE_RE.finditer(line))
        if escapes:
            events.append((line_index, "escape", escapes))
        hard_break = _hard_break_marker(line)
        if hard_break is not None:
            events.append((line_index, "hard_break", hard_break))
        table_body = line
        table_ranges = (
            None
            if (
                heading
                or definition
                or _INDENTED_CODE_RE.match(line)
                or _THEMATIC_BREAK_RE.fullmatch(line)
                or _SETEXT_RE.fullmatch(line)
                or html_tokens
            )
            else _shared_table_cell_ranges(table_body)
        )
        pipe_count = _unescaped_pipe_count(table_body)
        if table_ranges is not None and (
            pipe_count >= 2
            or (
                pipe_count == 1
                and table_body.lstrip().startswith("|")
                and table_body.rstrip().endswith("|")
            )
        ):
            events.append(
                (
                    line_index,
                    "table",
                    len(table_ranges),
                    bool(_TABLE_DELIMITER_RE.fullmatch(line)),
                )
            )
    return tuple(events)


def _link_syntax_signature(line: str) -> tuple[tuple[str, str], ...]:
    events: list[tuple[str, str]] = []
    occupied: list[tuple[int, int]] = []
    definition = _REFERENCE_DEFINITION_RE.match(line)
    if definition is not None:
        target = definition.group(2) or definition.group(3) or ""
        events.append(
            (
                "definition",
                repr((False, definition.group(1), target)),
            )
        )
        occupied.append(definition.span(0))

    code_ranges = tuple(
        (start, end)
        for start, end, _width, _content in _verifier_inline_code_ranges(line)
    )
    index = 0
    while index < len(line):
        image = (
            line.startswith("![", index)
            and not _is_escaped_character(line, index)
        )
        bracket_start = index + 1 if image else index
        if (
            bracket_start >= len(line)
            or line[bracket_start] != "["
            or _is_escaped_character(line, bracket_start)
            or any(start <= bracket_start < end for start, end in code_ranges)
            or any(start <= bracket_start < end for start, end in occupied)
        ):
            index += 1
            continue
        label_end = _matching_markdown_bracket(
            line, bracket_start, code_ranges=code_ranges
        )
        if label_end is None:
            index = bracket_start + 1
            continue
        label = line[bracket_start + 1 : label_end]
        after = label_end + 1
        while after < len(line) and line[after] in " \t":
            after += 1
        kind = "shortcut"
        protected = (image, label, label)
        syntax_end = label_end + 1
        if after < len(line) and line[after] == "(":
            destination_end = _matching_parenthesis(line, after)
            if destination_end is not None:
                kind = "inline"
                protected = (image, "", line[after + 1 : destination_end])
                syntax_end = destination_end + 1
        elif after < len(line) and line[after] == "[":
            reference_end = _matching_markdown_bracket(
                line, after, code_ranges=code_ranges
            )
            if reference_end is not None:
                reference_id = line[after + 1 : reference_end]
                kind = "full_or_collapsed"
                if reference_id:
                    protected = (image, "", reference_id)
                syntax_end = reference_end + 1
        events.append((kind, repr(protected)))
        occupied.append((index, syntax_end))
        index = max(syntax_end, bracket_start + 1)
    return tuple(events)


def _emphasis_markers(line: str) -> tuple[str, ...]:
    markers: list[str] = []
    index = 0
    while index < len(line):
        character = line[index]
        if character not in "*_" or _is_escaped_character(line, index):
            index += 1
            continue
        end = index + 1
        while end < len(line) and line[end] == character:
            end += 1
        before = line[index - 1] if index else ""
        after = line[end] if end < len(line) else ""
        if character == "_" and before.isalnum() and after.isalnum():
            index = end
            continue
        markers.append(line[index:end])
        index = end
    return tuple(markers)


def _hard_break_marker(line: str) -> str | None:
    trailing_spaces = len(line) - len(line.rstrip(" "))
    if trailing_spaces >= 2:
        return "spaces"
    backslashes = len(line) - len(line.rstrip("\\"))
    if backslashes % 2 == 1:
        return "backslash"
    return None
