"""Resolve which byte ranges Markdown structure owns and therefore forbids rewriting."""

from __future__ import annotations

import re
from collections.abc import Mapping
from collections.abc import Sequence
from functools import lru_cache
from typing import Any
from .markdown_patterns import (
    _FENCE_OPEN_RE,
    _HEADING_RE,
    _RAW_HTML_CODE_RE,
    _REFERENCE_DEFINITION_RE,
    _SETEXT_RE,
    _THEMATIC_BREAK_RE,
)
from .verdicts import _OwnedMarkdownRange, _SpanView


def _verification_container_view(
    body: str,
) -> tuple[int, str, tuple[str, ...], bool]:
    """Return immutable container ownership without importing parser internals."""

    position = 0
    key: list[str] = []
    while position < len(body):
        indent_start = position
        spaces = 0
        while position < len(body) and body[position] == " " and spaces < 4:
            position += 1
            spaces += 1
        if spaces == 4 or (position < len(body) and body[position] == "\t"):
            while position < len(body) and body[position] in " \t":
                position += 1
            return position, body[position:], tuple(key), True
        if position < len(body) and body[position] == ">":
            key.append("blockquote")
            position += 1
            if position < len(body) and body[position] in " \t":
                position += 1
            continue
        marker = re.match(r"(?:[-+*]|\d+[.)])(?=[ \t])", body[position:])
        if marker is not None:
            key.append("list")
            position += marker.end()
            whitespace_start = position
            while position < len(body) and body[position] in " \t":
                position += 1
            padding = body[whitespace_start:position]
            if "\t" in padding or len(padding) >= 5:
                return position, body[position:], tuple(key), True
            continue
        if position != indent_start:
            return position, body[position:], tuple(key), False
        break
    return position, body[position:], tuple(key), False


def _verification_blockquote_prefix_end(body: str, depth: int) -> int | None:
    position = 0
    for _ in range(depth):
        spaces = 0
        while position < len(body) and body[position] == " " and spaces < 3:
            position += 1
            spaces += 1
        if position >= len(body) or body[position] != ">":
            return None
        position += 1
        if position < len(body) and body[position] in " \t":
            position += 1
    return position


def _verification_indent_end_width(body: str, start: int) -> tuple[int, int]:
    position = start
    width = 0
    while position < len(body) and body[position] in " \t":
        if body[position] == "\t":
            width += 4 - width % 4
        else:
            width += 1
        position += 1
    return position, width


def _markdown_owned_ranges(text: str) -> tuple[_OwnedMarkdownRange, ...]:
    """Build verifier-owned paragraph/cell ranges from pristine Markdown."""

    starts = _line_starts(text)
    lines: list[dict[str, Any]] = []
    for line_number in range(1, len(starts) + 1):
        start, body_end = _line_body_bounds(text, starts, line_number)
        full_end = starts[line_number] if line_number < len(starts) else len(text)
        body = text[start:body_end]
        content_start, content, container_key, indented = (
            _verification_container_view(body)
        )
        lines.append(
            {
                "line_index": line_number,
                "start": start,
                "body_end": body_end,
                "full_end": full_end,
                "body": body,
                "content_start": content_start,
                "content": content,
                "container_key": container_key,
                "indented": indented,
                "new_list_item": "list" in container_key,
            }
        )

    active_quote_depth = 0
    active_list_indent: int | None = None
    active_container_key: tuple[str, ...] = ()
    for line in lines:
        if not line["body"].strip():
            active_quote_depth = 0
            active_list_indent = None
            active_container_key = ()
            continue
        if line["new_list_item"]:
            active_quote_depth = line["container_key"].count("blockquote")
            prefix_end = _verification_blockquote_prefix_end(
                line["body"], active_quote_depth
            )
            if prefix_end is None:
                active_quote_depth = 0
                active_list_indent = None
                active_container_key = ()
            else:
                active_list_indent = line["content_start"] - prefix_end
                active_container_key = line["container_key"]
            continue
        if active_list_indent is not None:
            prefix_end = _verification_blockquote_prefix_end(
                line["body"], active_quote_depth
            )
            if prefix_end is not None:
                indent_end, width = _verification_indent_end_width(
                    line["body"], prefix_end
                )
                if width >= active_list_indent:
                    inner_start, inner, inner_key, inner_code = (
                        _verification_container_view(line["body"][indent_end:])
                    )
                    line["content_start"] = indent_end + inner_start
                    line["content"] = inner
                    line["container_key"] = active_container_key + inner_key
                    line["indented"] = (
                        "\t" in line["body"][prefix_end:indent_end]
                        or width - active_list_indent >= 4
                        or inner_code
                    )
                    continue
            active_quote_depth = 0
            active_list_indent = None
            active_container_key = ()

    barriers: set[int] = set()
    table_cells: dict[int, tuple[tuple[int, int], ...]] = {}
    in_frontmatter = False
    fence: tuple[str, int] | None = None
    for index, line in enumerate(lines):
        content = line["content"]
        if in_frontmatter:
            barriers.add(index)
            if index > 0 and line["body"] in {"---", "..."}:
                in_frontmatter = False
            continue
        if index == 0 and line["body"] == "---":
            barriers.add(index)
            in_frontmatter = True
            continue
        if fence is not None:
            barriers.add(index)
            character, minimum = fence
            if re.fullmatch(
                rf" {{0,3}}{re.escape(character)}{{{minimum},}}[ \t]*", content
            ):
                fence = None
            continue
        opening = _FENCE_OPEN_RE.match(content)
        if opening is not None:
            marker = opening.group(2)
            fence = (marker[0], len(marker))
            barriers.add(index)
            continue
        is_setext = (_SETEXT_RE.fullmatch(content) is not None and not line["new_list_item"]
                     and not (index and lines[index - 1]["new_list_item"]))
        if is_setext:
            barriers.add(index)
            if index:
                barriers.add(index - 1)
            continue
        if (
            not line["body"].strip()
            or line["indented"]
            or _HEADING_RE.match(content)
            or _REFERENCE_DEFINITION_RE.match(content)
            or _THEMATIC_BREAK_RE.fullmatch(content)
            or _RAW_HTML_CODE_RE.match(content)
        ):
            barriers.add(index)
            continue

        # Markdown block ownership precedes generic pipe ownership.  The
        # parser's shared lexer owns exact link/image, code, quote, escape, and
        # C++ token semantics; only the cell ranges it returns may split a
        # verifier logical unit.
        cell_ranges = _shared_table_cell_ranges(content)
        if cell_ranges is not None:
            table_cells[index] = cell_ranges
            barriers.add(index)
            continue

    ranges: list[_OwnedMarkdownRange] = []
    group_start: int | None = None

    def flush(group_end: int) -> None:
        nonlocal group_start
        if group_start is None:
            return
        first = lines[group_start]
        last = lines[group_end]
        ranges.append(
            _OwnedMarkdownRange(
                first["start"] + first["content_start"],
                last["body_end"],
                first["line_index"],
                last["line_index"],
                None,
                "paragraph",
            )
        )
        group_start = None

    for index, line in enumerate(lines):
        if index in barriers:
            flush(index - 1)
            if index in table_cells:
                for cell_index, (cell_start, cell_end) in enumerate(
                    table_cells[index]
                ):
                    ranges.append(
                        _OwnedMarkdownRange(
                            line["start"] + line["content_start"] + cell_start,
                            line["start"] + line["content_start"] + cell_end,
                            line["line_index"],
                            line["line_index"],
                            cell_index,
                            "cell",
                        )
                    )
            elif line["body"].strip():
                ranges.append(
                    _OwnedMarkdownRange(
                        line["start"] + line["content_start"],
                        line["body_end"],
                        line["line_index"],
                        line["line_index"],
                        None,
                        "block",
                    )
                )
            continue
        if group_start is None:
            group_start = index
            continue
        previous = lines[index - 1]
        if (
            line["new_list_item"]
            or line["container_key"] != previous["container_key"]
        ):
            flush(index - 1)
            group_start = index
    if lines:
        flush(len(lines) - 1)
    return tuple(sorted(ranges, key=lambda item: (item.start, item.end)))


def _line_starts(text: str) -> tuple[int, ...]:
    starts = [0]
    for match in re.finditer(r"\r\n|\r|\n", text):
        starts.append(match.end())
    return tuple(starts)


def _line_body_bounds(
    text: str, starts: Sequence[int], line_number: int
) -> tuple[int, int]:
    start = starts[line_number - 1]
    end = starts[line_number] if line_number < len(starts) else len(text)
    if end > start and text[end - 1] == "\n":
        end -= 1
        if end > start and text[end - 1] == "\r":
            end -= 1
    elif end > start and text[end - 1] == "\r":
        end -= 1
    return start, end


_TABLE_RANGE_CACHE_LIMIT = 512


_TABLE_RANGE_CACHE_MAX_BODY = 8192


@lru_cache(maxsize=_TABLE_RANGE_CACHE_LIMIT)
def _cached_table_cell_ranges(
    body: str,
) -> tuple[tuple[int, int], ...] | None:
    from ..markdown.table_lexer import table_cell_ranges

    return table_cell_ranges(body)


def _shared_table_cell_ranges(
    body: str,
) -> tuple[tuple[int, int], ...] | None:
    """Use the parser's one public table lexer; do not duplicate its rules."""

    from ..markdown.table_lexer import table_cell_ranges

    if len(body) > _TABLE_RANGE_CACHE_MAX_BODY:
        return table_cell_ranges(body)
    return _cached_table_cell_ranges(body)


def _render_text_range(
    source: str,
    start: int,
    end: int,
    spans: Sequence[_SpanView],
    patch_map: Mapping[str, str],
) -> str:
    pieces: list[str] = []
    cursor = start
    for span in spans:
        if span.start < start or span.end > end:
            raise ValueError("prose span crosses its source logical-unit boundary")
        pieces.append(source[cursor:span.start])
        pieces.append(patch_map.get(span.span_id, span.text))
        cursor = span.end
    pieces.append(source[cursor:end])
    return "".join(pieces)
