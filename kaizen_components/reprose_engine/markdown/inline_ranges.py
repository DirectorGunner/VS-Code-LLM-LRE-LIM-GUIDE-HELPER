"""Mark the inline constructs a rewrite must preserve and the visible text it may rewrite."""

from __future__ import annotations

import re
from .code_detection import _cpp_statement_ranges, _eligible_visible_prose
from .document_model import _ContainerView, _Line, _TableData
from .doxygen_patterns import _DOXYGEN_CONTROL_RE
from .doxygen_scan import _doxygen_command_ranges, _doxygen_inventory_token_ranges
from .line_analysis import _paragraph_views
from .link_scanner import _link_data, _link_ranges
from .block_patterns import (
    _CPP_POINTER_TOKEN_RE,
    _ENTITY_RE,
    _HTML_CODE_RE,
    _HTML_TOKEN_RE,
    _IDENTIFIER_WITH_UNDERSCORE_RE,
    _MACRO_TOKEN_RE,
    _PATH_TOKEN_RE,
    _QUOTED_METADATA_RE,
    _URL_RE,
)
from .table_lexer import _cpp_literal_udl_ranges, _table_lex
from .text_scanning import _inline_code_ranges, _is_escaped, _merge_ranges


def _inline_formula_ranges(source: str) -> list[tuple[int, int]]:
    """Return the inline formula ranges already owned by Markdown parsing."""

    ranges: list[tuple[int, int]] = []
    position = 0
    while position < len(source):
        if source[position] == "$" and not _is_escaped(source, position):
            close = position + 1
            while close < len(source):
                if source[close] == "$" and not _is_escaped(source, close):
                    ranges.append((position, close + 1))
                    position = close
                    break
                close += 1
        position += 1
    for opener, closer in (("\\(", "\\)"), ("\\[", "\\]")):
        position = 0
        while True:
            start = source.find(opener, position)
            if start < 0:
                break
            end = source.find(closer, start + len(opener))
            if end < 0:
                ranges.append((start, start + len(opener)))
                position = start + len(opener)
            else:
                ranges.append((start, end + len(closer)))
                position = end + len(closer)
    return ranges


def _mark_inline_ranges(
    source: str,
    *,
    editable_label_ranges: tuple[tuple[int, int], ...] = (),
) -> list[tuple[int, int]]:
    # Template ownership is applied after structural parsing, without splitting its input.
    marked: list[tuple[int, int]] = []

    def mark(start: int, end: int) -> None:
        if end > start:
            marked.append((start, end))

    code_ranges = _inline_code_ranges(source)
    formula_ranges = _inline_formula_ranges(source)
    links = _link_data(source)
    link_owned_ranges: list[tuple[int, int]] = []
    for link in links:
        label_editable = link.label_is_rewriteable and any(
            editable_start <= link.label_start
            and link.label_end <= editable_end
            for editable_start, editable_end in editable_label_ranges
        )
        if not label_editable:
            link_owned_ranges.append((link.start, link.end))
            continue
        link_owned_ranges.extend(
            ((link.start, link.label_start), (link.label_end, link.end))
        )
        # Selecting an outer label does not authorize edits to nested links or
        # other protected constructs. No child label is selected by this call.
        link_owned_ranges.extend(
            (link.label_start + start, link.label_start + end)
            for start, end in _mark_inline_ranges(source[link.label_start:link.label_end])
        )
    protected = list(code_ranges) + list(formula_ranges) + list(link_owned_ranges)
    for pattern in (_HTML_CODE_RE, _HTML_TOKEN_RE, _URL_RE, _PATH_TOKEN_RE):
        protected.extend(
            (match.start(), match.end()) for match in pattern.finditer(source)
        )
    doxygen_protected = tuple(_merge_ranges(protected))

    # Doxygen operand ownership is resolved before generic Markdown emphasis
    # and escape scanning so starred environments and identity arguments stay
    # indivisible source tokens.
    marked.extend(
        _doxygen_command_ranges(source, protected_ranges=doxygen_protected)
    )
    marked.extend(_doxygen_inventory_token_ranges(source))

    # Inline code is immutable.  Link syntax and identity are immutable too;
    # only source-selected visible labels may be omitted from the link-owned
    # range so that the ordinary token scanner can partition their contents.
    marked.extend(code_ranges)
    marked.extend(link_owned_ranges)

    marked.extend(_cpp_literal_udl_ranges(source))
    marked.extend(_cpp_statement_ranges(source))

    # Inline formula delimiters and contents are functional data.
    marked.extend(formula_ranges)

    for pattern in (
        _HTML_CODE_RE,
        _HTML_TOKEN_RE,
        _URL_RE,
        _PATH_TOKEN_RE,
        _ENTITY_RE,
        _QUOTED_METADATA_RE,
        _IDENTIFIER_WITH_UNDERSCORE_RE,
        _CPP_POINTER_TOKEN_RE,
        _MACRO_TOKEN_RE,
        _DOXYGEN_CONTROL_RE,
    ):
        for match in pattern.finditer(source):
            mark(match.start(), match.end())

    # Escapes (including a terminal backslash), formatting markers, and table
    # escapes are immutable source structure.
    for match in re.finditer(r"\\(?:.|$)|[*_~]+", source):
        mark(match.start(), match.end())
    for position, char in enumerate(source):
        if char == "|":
            mark(position, position + 1)

    return _merge_ranges(marked)


def _document_inline_ranges(
    text: str,
    lines: tuple[_Line, ...],
    views: tuple[_ContainerView, ...],
    frozen: set[int],
    table_data: dict[int, _TableData],
) -> dict[int, tuple[tuple[int, int], ...]]:
    """Map multiline inline constructs to absolute body ranges by source line.

    Block-owned and table-owned lines are barriers.  This prevents delimiters
    appearing inside fenced code, frontmatter, HTML, or a physical table row
    from claiming narrative in a later block.
    """

    paragraph_views, new_list_item = _paragraph_views(lines, views)

    barriers = set(frozen) | set(table_data)
    for index, view in enumerate(paragraph_views):
        lexed = _table_lex(view.content)
        if (
            not lines[index].body.strip()
            or (
                lexed is not None
                and (lexed.ambiguous or len(lexed.cells) >= 2)
            )
        ):
            barriers.add(index)

    protected: dict[int, list[tuple[int, int]]] = {}
    index = 0
    while index < len(lines):
        if index in barriers:
            index += 1
            continue
        container_key = paragraph_views[index].container_key
        group_start = index
        index += 1
        while (
            index < len(lines)
            and index not in barriers
            and index not in new_list_item
            and paragraph_views[index].container_key == container_key
        ):
            index += 1
        group_end = index
        absolute_start = (
            lines[group_start].start + paragraph_views[group_start].content_start
        )
        absolute_end = lines[group_end - 1].body_end
        source = text[absolute_start:absolute_end]
        multiline = []
        for local_start, local_end in (
            _inline_code_ranges(source) + _link_ranges(source)
        ):
            construct = source[local_start:local_end]
            if "\n" in construct or "\r" in construct:
                multiline.append(
                    (absolute_start + local_start, absolute_start + local_end)
                )
        if not multiline:
            continue
        for line_index in range(group_start, group_end):
            content_start = (
                lines[line_index].start + paragraph_views[line_index].content_start
            )
            body_end = lines[line_index].body_end
            for range_start, range_end in multiline:
                overlap_start = max(content_start, range_start)
                overlap_end = min(body_end, range_end)
                if overlap_end > overlap_start:
                    protected.setdefault(line_index, []).append(
                        (overlap_start, overlap_end)
                    )

    return {
        line_index: tuple(_merge_ranges(ranges))
        for line_index, ranges in protected.items()
    }


def _document_link_label_ownership(
    text: str,
    lines: tuple[_Line, ...],
    views: tuple[_ContainerView, ...],
    frozen: set[int],
    table_data: dict[int, _TableData],
) -> tuple[
    dict[int, tuple[tuple[int, int], ...]],
    dict[int, tuple[tuple[int, int], ...]],
]:
    """Map eligible paragraph labels and wholly link-owned paragraph lines."""

    paragraph_views, new_list_item = _paragraph_views(lines, views)
    barriers = set(frozen) | set(table_data)
    for index, view in enumerate(paragraph_views):
        lexed = _table_lex(view.content)
        if (
            not lines[index].body.strip()
            or (
                lexed is not None
                and (lexed.ambiguous or len(lexed.cells) >= 2)
            )
        ):
            barriers.add(index)

    labels: dict[int, list[tuple[int, int]]] = {}
    link_only_owned: dict[int, tuple[tuple[int, int], ...]] = {}
    index = 0
    while index < len(lines):
        if index in barriers:
            index += 1
            continue
        container_key = paragraph_views[index].container_key
        group_start = index
        index += 1
        while (
            index < len(lines)
            and index not in barriers
            and index not in new_list_item
            and paragraph_views[index].container_key == container_key
        ):
            index += 1
        group_end = index
        absolute_start = (
            lines[group_start].start + paragraph_views[group_start].content_start
        )
        absolute_end = lines[group_end - 1].body_end
        source = text[absolute_start:absolute_end]
        links = [link for link in _link_data(source) if link.complete]
        eligible_links = (
            tuple(link for link in links if link.label_is_rewriteable)
            if _eligible_visible_prose(source)
            else ()
        )
        absolute_labels = tuple(
            (absolute_start + link.label_start, absolute_start + link.label_end)
            for link in eligible_links
        )
        for line_index in range(group_start, group_end):
            content_start = (
                lines[line_index].start + paragraph_views[line_index].content_start
            )
            body_end = lines[line_index].body_end
            ranges = [
                (max(content_start, label_start), min(body_end, label_end))
                for label_start, label_end in absolute_labels
                if label_end > content_start and label_start < body_end
            ]
            if ranges:
                labels.setdefault(line_index, []).extend(ranges)

        cursor = 0
        link_only = bool(links)
        for link in links:
            if re.fullmatch(r"[\s>|,;:\-\u2192]*", source[cursor : link.start]) is None:
                link_only = False
                break
            cursor = link.end
        if not link_only or re.fullmatch(
            r"[\s>|,;:\-\u2192]*", source[cursor:]
        ) is None:
            continue
        for line_index in range(group_start, group_end):
            content_start = (
                lines[line_index].start + paragraph_views[line_index].content_start
            )
            body_end = lines[line_index].body_end
            ranges = [
                (max(content_start, label_start), min(body_end, label_end))
                for label_start, label_end in absolute_labels
                if label_end > content_start and label_start < body_end
            ]
            # An empty tuple deliberately owns destination-only lines too.
            link_only_owned[line_index] = tuple(_merge_ranges(ranges))
    return (
        {
            line_index: tuple(_merge_ranges(ranges))
            for line_index, ranges in labels.items()
        },
        link_only_owned,
    )
