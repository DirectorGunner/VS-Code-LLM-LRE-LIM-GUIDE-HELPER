"""Resolve fence, blockquote, indentation, and list-continuation boundaries on a line."""

from __future__ import annotations

import re
from .document_model import _ContainerView
from .text_scanning import _is_escaped


def _container_view(body: str) -> _ContainerView:
    """Strip immutable quote/list containers without hiding code indentation."""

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
            return _ContainerView(position, body[position:], tuple(key), True)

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
                return _ContainerView(position, body[position:], tuple(key), True)
            continue

        # Up to three indentation spaces are immutable layout, not prose.
        if position != indent_start:
            return _ContainerView(position, body[position:], tuple(key), False)
        break
    return _ContainerView(position, body[position:], tuple(key), False)


def _quote_close(source: str, start: int, quote: str) -> int | None:
    cursor = start + 1
    while cursor < len(source):
        if source[cursor] == quote and not _is_escaped(source, cursor):
            return cursor
        cursor += 1
    return None


def _fence_close_content(body: str) -> str:
    """Remove indentation and blockquote markers, but never list markers."""

    position = 0
    while True:
        spaces = 0
        while position < len(body) and body[position] == " " and spaces < 3:
            position += 1
            spaces += 1
        if position < len(body) and body[position] == ">":
            position += 1
            if position < len(body) and body[position] in " \t":
                position += 1
            continue
        return body[position:]


def _blockquote_prefix_end(body: str, depth: int) -> int | None:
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


def _indent_width(body: str, start: int) -> int:
    return _indent_end_and_width(body, start)[1]


def _indent_end_and_width(body: str, start: int) -> tuple[int, int]:
    width = 0
    position = start
    while position < len(body) and body[position] in " \t":
        if body[position] == "\t":
            width += 4 - (width % 4)
        else:
            width += 1
        position += 1
    return position, width


def _list_continuation_view(
    body: str,
    *,
    quote_depth: int,
    list_indent: int,
    container_key: tuple[str, ...],
) -> _ContainerView | None:
    prefix_end = _blockquote_prefix_end(body, quote_depth)
    if prefix_end is None:
        return None
    indent_end, width = _indent_end_and_width(body, prefix_end)
    if width < list_indent:
        return None
    extra_indent = width - list_indent
    inner = _container_view(body[indent_end:])
    return _ContainerView(
        content_start=indent_end + inner.content_start,
        content=inner.content,
        container_key=container_key + inner.container_key,
        indented_code=(
            "\t" in body[prefix_end:indent_end]
            or extra_indent >= 4
            or inner.indented_code
        ),
    )


def _fence_close_for_container(
    body: str,
    *,
    quote_depth: int,
    list_indent: int | None,
) -> str | None:
    if list_indent is None:
        return _fence_close_content(body)
    prefix_end = _blockquote_prefix_end(body, quote_depth)
    if prefix_end is None:
        return None
    indent_end, width = _indent_end_and_width(body, prefix_end)
    additional = width - list_indent
    if additional < 0 or additional > 3:
        return None
    return body[indent_end:]


def _fence_container_exited(
    body: str,
    view: _ContainerView,
    *,
    quote_depth: int,
    list_indent: int | None,
) -> bool:
    current_quote_depth = view.container_key.count("blockquote")
    if current_quote_depth < quote_depth:
        return True
    if list_indent is None or not body.strip():
        return False
    prefix_end = _blockquote_prefix_end(body, quote_depth)
    if prefix_end is None:
        return True
    return _indent_width(body, prefix_end) < list_indent


def _is_thematic_break(value: str) -> bool:
    stripped = value.strip()
    return bool(
        re.fullmatch(r"(?:\*\s*){3,}", stripped)
        or re.fullmatch(r"(?:-\s*){3,}", stripped)
        or re.fullmatch(r"(?:_\s*){3,}", stripped)
    )
