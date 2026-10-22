"""Locate Doxygen command, operand, reference, and remainder ranges inside a physical line."""

from __future__ import annotations

import re
from pathlib import PurePosixPath
from .document_model import MarkdownError, _Line
from .doxygen_patterns import (
    _DOXYGEN_INVENTORY_AT_RE,
    _DOXYGEN_NO_OPERAND_COMMANDS,
    _DOXYGEN_OPERAND_SHAPES,
    _DOXYGEN_PARAM_DIRECTION_RE,
    _DOXYGEN_WORD_COMMAND_RE,
)
from .text_scanning import _is_escaped


def _validate_rel(rel: str) -> None:
    if not isinstance(rel, str):
        raise TypeError("rel must be a string")
    if not rel or "\\" in rel or rel.startswith("/") or rel.endswith("/"):
        raise MarkdownError("rel must be a non-empty POSIX relative path")
    path = PurePosixPath(rel)
    if path.is_absolute() or any(part in {"", ".", ".."} for part in rel.split("/")):
        raise MarkdownError("rel must be a canonical POSIX relative path")


def _split_lines(text: str) -> tuple[_Line, ...]:
    lines: list[_Line] = []
    cursor = 0
    line_index = 1
    length = len(text)
    while cursor < length:
        body_end = cursor
        while body_end < length and text[body_end] not in "\r\n":
            body_end += 1
        if body_end == length:
            end = body_end
            newline = ""
        elif text[body_end] == "\r" and body_end + 1 < length and text[body_end + 1] == "\n":
            end = body_end + 2
            newline = "\r\n"
        else:
            end = body_end + 1
            newline = text[body_end:end]
        lines.append(
            _Line(
                index=line_index,
                start=cursor,
                body_end=body_end,
                end=end,
                body=text[cursor:body_end],
                newline=newline,
            )
        )
        cursor = end
        line_index += 1
    return tuple(lines)


def _newline_metadata(lines: tuple[_Line, ...]) -> tuple[tuple[str, ...], str | None, str | None]:
    sequences = tuple(line.newline for line in lines if line.newline)
    if not sequences:
        style = None
    elif all(item == sequences[0] for item in sequences):
        style = sequences[0]
    else:
        style = "mixed"
    final = lines[-1].newline if lines and lines[-1].newline else None
    return sequences, style, final


def _doxygen_operand_end(source: str, position: int) -> int | None:
    """Return one quoted/balanced Doxygen operand end."""

    while position < len(source) and source[position] in " \t":
        position += 1
    if position >= len(source) or source[position] in "\r\n|`":
        return None

    start = position
    stack: list[str] = []
    quote: str | None = None
    pairs = {"(": ")", "[": "]", "{": "}"}
    while position < len(source):
        char = source[position]
        if char in "\r\n":
            break
        if quote is not None:
            if char == "\\" and position + 1 < len(source):
                position += 2
                continue
            position += 1
            if char == quote:
                quote = None
            continue
        if char in {'"', "'"}:
            quote = char
            position += 1
            continue
        if char == "\\" and position + 1 < len(source):
            position += 2
            continue
        if char in pairs:
            stack.append(pairs[char])
            position += 1
            continue
        if char == "<":
            line_end = len(source)
            for newline in ("\r", "\n"):
                candidate = source.find(newline, position + 1)
                if candidate >= 0:
                    line_end = min(line_end, candidate)
            if source.find(">", position + 1, line_end) >= 0:
                stack.append(">")
            position += 1
            continue
        if stack and char == stack[-1]:
            stack.pop()
            position += 1
            continue
        if not stack and (char.isspace() or char in "|`"):
            break
        position += 1
    return position if position > start else None


def _doxygen_next_operand_end(source: str, position: int) -> int | None:
    """Return the next operand only when horizontal whitespace separates it."""

    if position >= len(source) or source[position] not in " \t":
        return None
    return _doxygen_operand_end(source, position)


def _doxygen_reference_end(source: str, position: int) -> int | None:
    """Consume one reference plus explicitly comma/semicolon-separated peers."""

    end = _doxygen_next_operand_end(source, position)
    if end is None:
        return None
    while end > position and source[end - 1] in ",;":
        next_end = _doxygen_next_operand_end(source, end)
        if next_end is None:
            break
        end = next_end
    return end


def _doxygen_remainder_end(
    source: str,
    position: int,
    protected_ranges: tuple[tuple[int, int], ...],
) -> int | None:
    """Return a trimmed source-line remainder without crossing Markdown owners."""

    if position >= len(source) or source[position] not in " \t":
        return None
    cursor = position
    while cursor < len(source) and source[cursor] in " \t":
        cursor += 1
    if cursor >= len(source) or source[cursor] in "\r\n|`":
        return None

    line_end = len(source)
    for newline in ("\r", "\n"):
        candidate = source.find(newline, cursor)
        if candidate >= 0:
            line_end = min(line_end, candidate)
    for protected_start, _ in protected_ranges:
        if cursor <= protected_start < line_end:
            line_end = protected_start
            break
    boundary = cursor
    while boundary < line_end:
        if source[boundary] == "|" and not _is_escaped(source, boundary):
            line_end = boundary
            break
        if source[boundary] == "`" and not _is_escaped(source, boundary):
            line_end = boundary
            break
        boundary += 1
    while line_end > cursor and source[line_end - 1] in " \t":
        line_end -= 1
    return line_end if line_end > cursor else None


def _doxygen_command_boundary_is_valid(
    source: str,
    match: re.Match[str],
    shape: str | None,
) -> bool:
    if match.end() >= len(source) or source[match.end()].isspace():
        return True
    if shape == "param" and source[match.end()] == "[":
        return True
    return shape == "references" and source[match.end()] == ":"


def _doxygen_command_ranges(
    source: str,
    *,
    protected_ranges: tuple[tuple[int, int], ...] = (),
) -> list[tuple[int, int]]:
    """Return ranges owned by known Doxygen commands and declared operands."""

    ranges: list[tuple[int, int]] = []
    for match in _DOXYGEN_WORD_COMMAND_RE.finditer(source):
        if _is_escaped(source, match.start()):
            continue
        if any(
            protected_start <= match.start() < protected_end
            for protected_start, protected_end in protected_ranges
        ):
            continue
        command = match.group("command")
        shape = _DOXYGEN_OPERAND_SHAPES.get(command)
        if shape is None and command not in _DOXYGEN_NO_OPERAND_COMMANDS:
            continue
        if not _doxygen_command_boundary_is_valid(source, match, shape):
            continue

        end = match.end()
        cursor = end
        if shape == "param":
            direction = _DOXYGEN_PARAM_DIRECTION_RE.match(source, cursor)
            if direction is not None:
                cursor = direction.end()
                end = cursor
            operand_end = _doxygen_next_operand_end(source, cursor)
            if operand_end is not None:
                end = operand_end
        elif shape == "first":
            operand_end = _doxygen_next_operand_end(source, cursor)
            if operand_end is not None:
                end = operand_end
        elif shape == "references":
            if cursor < len(source) and source[cursor] == ":":
                cursor += 1
                end = cursor
            reference_end = _doxygen_reference_end(source, cursor)
            if reference_end is not None:
                end = reference_end
        elif shape == "two":
            for _ in range(2):
                operand_end = _doxygen_next_operand_end(source, cursor)
                if operand_end is None:
                    break
                end = operand_end
                cursor = operand_end
        elif shape in {"all", "remainder"}:
            remainder_end = _doxygen_remainder_end(
                source, cursor, protected_ranges
            )
            if remainder_end is not None:
                end = remainder_end
        ranges.append((match.start(), end))
    return ranges


def _doxygen_inventory_token_ranges(source: str) -> list[tuple[int, int]]:
    return [
        (match.start(), match.end())
        for match in _DOXYGEN_INVENTORY_AT_RE.finditer(source)
        if not _is_escaped(source, match.start())
    ]


def _starts_known_doxygen_word_command(source: str) -> bool:
    match = _DOXYGEN_WORD_COMMAND_RE.match(source)
    if match is None:
        return False
    command = match.group("command")
    shape = _DOXYGEN_OPERAND_SHAPES.get(command)
    return bool(
        (shape is not None or command in _DOXYGEN_NO_OPERAND_COMMANDS)
        and _doxygen_command_boundary_is_valid(source, match, shape)
    )
