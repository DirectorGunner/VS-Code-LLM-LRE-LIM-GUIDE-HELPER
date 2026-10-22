"""Claim Doxygen command operands and remainders so a rewrite cannot disturb them."""

from __future__ import annotations

import re
from .cpp_patterns import _DOXYGEN_OPERAND_SHAPES
from .markdown_patterns import (
    _AUTOLINK_RE,
    _BARE_URL_RE,
    _HTML_CODE_ELEMENT_RE,
    _INLINE_LINK_RE,
    _RAW_HTML_CODE_RE,
    _REFERENCE_DEFINITION_RE,
    _REFERENCE_LINK_RE,
    _SHORTCUT_REFERENCE_RE,
)
from .prose_patterns import _DOXYGEN_COMMAND_HEAD_RE
from .text_signature_spans import _verifier_inline_code_ranges
from .verdicts import _CriticalToken


def _doxygen_line_end(text: str, start: int) -> int:
    end = len(text)
    for marker in ("\r", "\n"):
        found = text.find(marker, start)
        if found >= 0:
            end = min(end, found)
    return end


def _doxygen_skip_horizontal(text: str, start: int, end: int) -> int:
    while start < end and text[start] in " \t":
        start += 1
    return start


def _doxygen_operand_range(
    text: str, start: int, line_end: int
) -> tuple[int, int] | None:
    """Read one parser-equivalent Doxygen operand from a physical line."""

    start = _doxygen_skip_horizontal(text, start, line_end)
    if start >= line_end or text[start] in "|`":
        return None
    pairs = {"(": ")", "[": "]", "{": "}", "<": ">"}
    stack: list[str] = []
    quote: str | None = None
    first_unbalanced_boundary: int | None = None
    index = start
    while index < line_end:
        character = text[index]
        if character == "\\" and index + 1 < line_end:
            index += 2
            continue
        if quote is not None:
            if character == quote:
                quote = None
            elif (
                first_unbalanced_boundary is None
                and (character.isspace() or character in "|`")
            ):
                first_unbalanced_boundary = index
            index += 1
            continue
        if character in {'"', "'"}:
            quote = character
            index += 1
            continue
        if character in pairs:
            stack.append(pairs[character])
            index += 1
            continue
        if stack and character == stack[-1]:
            stack.pop()
            index += 1
            continue
        if character.isspace() or character in "|`":
            if not stack:
                break
            if first_unbalanced_boundary is None:
                first_unbalanced_boundary = index
        index += 1
    if (quote is not None or stack) and first_unbalanced_boundary is not None:
        index = first_unbalanced_boundary
    if index <= start:
        return None
    return start, index


def _doxygen_remainder_range(
    text: str, start: int, line_end: int
) -> tuple[int, int] | None:
    """Read a declaration/pattern remainder without absorbing Markdown."""

    start = _doxygen_skip_horizontal(text, start, line_end)
    if start >= line_end or text[start] in "|`":
        return None
    pairs = {"(": ")", "[": "]", "{": "}", "<": ">"}
    stack: list[str] = []
    quote: str | None = None
    first_unbalanced_markup: int | None = None
    index = start
    while index < line_end:
        character = text[index]
        if character == "\\" and index + 1 < line_end:
            index += 2
            continue
        if quote is not None:
            if character == quote:
                quote = None
            elif (
                first_unbalanced_markup is None and character in "|`"
            ):
                first_unbalanced_markup = index
            index += 1
            continue
        if character in {'"', "'"}:
            quote = character
        elif character in pairs:
            stack.append(pairs[character])
        elif stack and character == stack[-1]:
            stack.pop()
        elif character in "|`":
            if not stack:
                break
            if first_unbalanced_markup is None:
                first_unbalanced_markup = index
        index += 1
    if (quote is not None or stack) and first_unbalanced_markup is not None:
        index = first_unbalanced_markup
    while index > start and text[index - 1] in " \t":
        index -= 1
    if index <= start:
        return None
    return start, index


def _doxygen_excluded_ranges(text: str) -> tuple[tuple[int, int], ...]:
    """Return syntax in which Doxygen-looking text is data, not a command."""

    ranges: list[tuple[int, int]] = [
        (start, end)
        for start, end, _width, _code in _verifier_inline_code_ranges(text)
    ]
    for pattern in (
        _HTML_CODE_ELEMENT_RE,
        _RAW_HTML_CODE_RE,
        _AUTOLINK_RE,
        _BARE_URL_RE,
        _REFERENCE_DEFINITION_RE,
    ):
        ranges.extend(match.span(0) for match in pattern.finditer(text))
    ranges.extend(match.span(2) for match in _INLINE_LINK_RE.finditer(text))
    for match in _REFERENCE_LINK_RE.finditer(text):
        if match.group(2):
            ranges.append(match.span(2))
        else:
            # A collapsed reference's label is its source identity.
            ranges.append(match.span(1))
    for match in _SHORTCUT_REFERENCE_RE.finditer(text):
        suffix = text[match.end() :].lstrip(" \t")
        if not suffix.startswith(("(", "[")):
            ranges.append(match.span(1))
    return tuple(ranges)


def _doxygen_argument_claims(
    text: str,
) -> tuple[tuple[int, int, tuple[_CriticalToken, ...]], ...]:
    """Return data-driven command/operand claims and their occupied syntax."""

    claims: list[tuple[int, int, tuple[_CriticalToken, ...]]] = []
    excluded_ranges = _doxygen_excluded_ranges(text)
    for match in _DOXYGEN_COMMAND_HEAD_RE.finditer(text):
        if any(
            start <= match.start() < end for start, end in excluded_ranges
        ):
            continue
        if match.group(0).startswith("@"):
            preceding = match.start() - 1
            backslashes = 0
            while preceding >= 0 and text[preceding] == "\\":
                backslashes += 1
                preceding -= 1
            if backslashes % 2 or (
                match.start() > 0 and text[match.start() - 1] == "$"
            ):
                continue
        command = match.group(1)
        shape = _DOXYGEN_OPERAND_SHAPES.get(command)
        if shape is None:
            continue
        line_end = _doxygen_line_end(text, match.end())
        cursor = match.end()
        command_key = text[match.start() : match.end()]
        if shape == "param":
            direction_start = _doxygen_skip_horizontal(text, cursor, line_end)
            if direction_start < line_end and text[direction_start] == "[":
                direction_end = text.find("]", direction_start + 1, line_end)
                if direction_end >= 0:
                    direction = re.sub(
                        r"[ \t]", "", text[direction_start + 1 : direction_end]
                    )
                    if direction in {"in", "out", "in,out", "out,in"}:
                        command_key += text[direction_start : direction_end + 1]
                        cursor = direction_end + 1
            shape = "first"

        operand_ranges: list[tuple[int, int]] = []
        reference_separators: list[tuple[int, int]] = []
        if shape == "remainder":
            operand = _doxygen_remainder_range(text, cursor, line_end)
            if operand is not None:
                operand_ranges.append(operand)
        elif shape == "references":
            if cursor < line_end and text[cursor] == ":":
                command_key += ":"
                cursor += 1
            operand = _doxygen_operand_range(text, cursor, line_end)
            while operand is not None:
                operand_ranges.append(operand)
                start, end = operand
                if text[end - 1] not in ",;":
                    break
                next_operand = _doxygen_operand_range(text, end, line_end)
                if next_operand is None:
                    break
                reference_separators.append((end - 1, end))
                operand = next_operand
        elif shape == "all":
            while True:
                operand = _doxygen_operand_range(text, cursor, line_end)
                if operand is None:
                    break
                operand_ranges.append(operand)
                cursor = operand[1]
        else:
            limit = 2 if shape == "two" else 1
            for _ordinal in range(limit):
                operand = _doxygen_operand_range(text, cursor, line_end)
                if operand is None:
                    break
                operand_ranges.append(operand)
                cursor = operand[1]
        if not operand_ranges:
            continue

        argument_tokens: list[_CriticalToken] = []
        for ordinal, (start, end) in enumerate(operand_ranges, 1):
            separator = next(
                (
                    (separator_start, separator_end)
                    for separator_start, separator_end in reference_separators
                    if separator_start == end - 1
                ),
                None,
            )
            token_end = end - 1 if separator is not None else end
            operand_text = text[start:token_end]
            if shape == "all":
                value = f"{command_key} {operand_text}"
            elif shape == "two":
                value = f"{command_key}#{ordinal} {operand_text}"
            else:
                value = f"{command_key} {operand_text}"
            argument_tokens.append(
                _CriticalToken("documentation_argument", value, start, token_end)
            )
        argument_tokens.extend(
            _CriticalToken(
                "documentation_separator",
                f"{command_key} {text[start:end]}",
                start,
                end,
            )
            for start, end in reference_separators
        )
        claims.append(
            (match.start(), operand_ranges[-1][1], tuple(argument_tokens))
        )
    return tuple(claims)
