"""Markdown and code spans of verified text: the visible text of a markdown line, inline and multiline code ranges, delimiter matching, and the exact API navigation breadcrumb."""

from __future__ import annotations

import html
import re
from collections.abc import Sequence

from .owned_ranges import _markdown_owned_ranges
from .unicode_security import _is_escaped_character


def _is_exact_api_navigation_breadcrumb(value: str) -> bool:
    """Recognize increasing path-identity links on one origin, independent of publisher."""
    from urllib.parse import urlsplit
    from ..markdown.link_scanner import _link_data

    parts = value.strip().split(" > ")
    if len(parts) < 2:
        return False
    paths: list[str] = []
    origin = None
    for part in parts:
        links = _link_data(part)
        if len(links) != 1:
            return False
        link = links[0]
        if not link.complete or link.is_image or link.form != "inline" or link.start != 0 or link.end != len(part):
            return False
        label = part[link.label_start:link.label_end]
        if not label or any(character.isspace() for character in label):
            return False
        try:
            destination = urlsplit(part[link.identity_start:link.identity_end])
        except ValueError:
            return False
        if destination.query or destination.fragment or not destination.path.endswith('/' + label):
            return False
        current_origin = (destination.scheme, destination.netloc, destination.path[:-len(label)])
        if origin is not None and current_origin != origin:
            return False
        origin = current_origin
        paths.append(label)
    for previous, current in zip(paths, paths[1:]):
        prefix = previous + "/"
        if not current.startswith(prefix):
            return False
        added_segment = current[len(prefix) :]
        if not added_segment or "/" in added_segment:
            return False
    return True


def _visible_markdown_text(value: str) -> str:
    """Project source Markdown to visible text while discarding destinations."""

    output: list[str] = []
    index = 0
    while index < len(value):
        character = value[index]
        if character == "\\" and index + 1 < len(value):
            output.append(value[index + 1])
            index += 2
            continue
        if character == "`":
            run_end = index + 1
            while run_end < len(value) and value[run_end] == "`":
                run_end += 1
            width = run_end - index
            close = _exact_backtick_close(value, run_end, width)
            if close is not None:
                output.extend((" ", value[run_end:close], " "))
                index = close + width
                continue
            index = run_end
            continue
        if value.startswith("<!--", index):
            close = value.find("-->", index + 4)
            if close >= 0:
                index = close + 3
                continue
        if character == "<":
            close = value.find(">", index + 1)
            if close >= 0:
                body = value[index + 1 : close]
                if re.match(r"/?[A-Za-z!]|(?:https?://|mailto:)", body):
                    index = close + 1
                    continue
        image_prefix = character == "!" and index + 1 < len(value) and value[index + 1] == "["
        bracket_start = index + 1 if image_prefix else index
        if bracket_start < len(value) and value[bracket_start] == "[":
            label_end = _matching_markdown_bracket(value, bracket_start)
            if label_end is not None:
                label = value[bracket_start + 1 : label_end]
                after = label_end + 1
                while after < len(value) and value[after] in " \t":
                    after += 1
                destination_end: int | None = None
                if after < len(value) and value[after] == "(":
                    destination_end = _matching_parenthesis(value, after)
                elif after < len(value) and value[after] == "[":
                    destination_end = _matching_markdown_bracket(value, after)
                output.extend((" ", _visible_markdown_text(label), " "))
                index = (
                    destination_end + 1
                    if destination_end is not None
                    else label_end + 1
                )
                continue
        output.append(character)
        index += 1
    return html.unescape("".join(output))


def _exact_backtick_close(value: str, start: int, width: int) -> int | None:
    index = start
    while index < len(value):
        if value[index] != "`":
            index += 1
            continue
        end = index + 1
        while end < len(value) and value[end] == "`":
            end += 1
        if end - index == width:
            return index
        index = end
    return None


def _verifier_inline_code_ranges(
    value: str,
) -> tuple[tuple[int, int, int, str], ...]:
    """Return exact-run code ranges as ``start, end, width, content``."""

    ranges: list[tuple[int, int, int, str]] = []
    index = 0
    while index < len(value):
        if value[index] != "`" or _is_escaped_character(value, index):
            index += 1
            continue
        run_end = index + 1
        while run_end < len(value) and value[run_end] == "`":
            run_end += 1
        width = run_end - index
        close = _exact_backtick_close(value, run_end, width)
        if close is None:
            ranges.append((index, run_end, width, ""))
            index = run_end
            continue
        ranges.append(
            (index, close + width, width, value[run_end:close])
        )
        index = close + width
    return tuple(ranges)


def _multiline_code_signature(text: str) -> tuple[tuple[int, str], ...]:
    signature: list[tuple[int, str]] = []
    for owned in _markdown_owned_ranges(text):
        if owned.kind != "paragraph" or owned.line_index == owned.line_end_index:
            continue
        value = text[owned.start : owned.end]
        for _start, _end, width, content in _verifier_inline_code_ranges(value):
            if "\n" in content or "\r" in content:
                signature.append((width, content))
    return tuple(signature)


def _matching_markdown_bracket(
    value: str,
    start: int,
    *,
    code_ranges: Sequence[tuple[int, int]] | None = None,
) -> int | None:
    if code_ranges is None:
        code_ranges = tuple(
            (code_start, code_end)
            for code_start, code_end, _width, _content in (
                _verifier_inline_code_ranges(value)
            )
        )
    depth = 1
    index = start + 1
    while index < len(value):
        code_end = next(
            (
                range_end
                for range_start, range_end in code_ranges
                if range_start <= index < range_end
            ),
            None,
        )
        if code_end is not None:
            index = code_end
            continue
        if value[index] == "\\":
            index += 2
            continue
        if value[index] == "[":
            depth += 1
        elif value[index] == "]":
            depth -= 1
            if depth == 0:
                return index
        index += 1
    return None


def _matching_parenthesis(value: str, start: int) -> int | None:
    depth = 1
    index = start + 1
    while index < len(value):
        if value[index] == "\\":
            index += 2
            continue
        if value[index] == "(":
            depth += 1
        elif value[index] == ")":
            depth -= 1
            if depth == 0:
                return index
        index += 1
    return None
