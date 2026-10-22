"""Primitive scanning over one Markdown text: escapes, inline-code spans, and range merging."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..classification.catalog import CatalogPattern


def _is_escaped(source: str, position: int) -> bool:
    backslashes = 0
    position -= 1
    while position >= 0 and source[position] == "\\":
        backslashes += 1
        position -= 1
    return bool(backslashes % 2)


def _exact_backtick_close(source: str, start: int, run_length: int) -> int | None:
    """Return the next exact matching backtick run, never a longer run."""

    cursor = start
    while cursor < len(source):
        position = source.find("`", cursor)
        if position < 0:
            return None
        end = position + 1
        while end < len(source) and source[end] == "`":
            end += 1
        if end - position == run_length:
            return position
        cursor = end
    return None


def _inline_code_ranges(source: str) -> list[tuple[int, int]]:
    """Return exact-run inline-code ranges, including multiline spans."""

    runs: list[tuple[int, int]] = []
    position = 0
    while position < len(source):
        if source[position] != "`" or _is_escaped(source, position):
            position += 1
            continue
        run_end = position + 1
        while run_end < len(source) and source[run_end] == "`":
            run_end += 1
        runs.append((position, run_end))
        position = run_end

    next_same_width: list[int | None] = [None] * len(runs)
    last_by_width: dict[int, int] = {}
    for run_index in range(len(runs) - 1, -1, -1):
        start, end = runs[run_index]
        width = end - start
        next_same_width[run_index] = last_by_width.get(width)
        last_by_width[width] = run_index

    ranges: list[tuple[int, int]] = []
    run_index = 0
    while run_index < len(runs):
        start, end = runs[run_index]
        close_index = next_same_width[run_index]
        if close_index is None:
            ranges.append((start, end))
            run_index += 1
        else:
            ranges.append((start, runs[close_index][1]))
            run_index = close_index + 1
    return ranges


def _first_match_outside_inline_code(
    pattern: re.Pattern[str] | CatalogPattern,
    source: str,
    additional_protected: tuple[tuple[int, int], ...] = (),
) -> re.Match[str] | None:
    """Find an unescaped opener not owned by an exact inline-code span."""

    protected = _inline_code_ranges(source) + list(additional_protected)
    for match in pattern.finditer(source):
        if _is_escaped(source, match.start()):
            continue
        if any(start <= match.start() < end for start, end in protected):
            continue
        return match
    return None


def _merge_ranges(ranges: list[tuple[int, int]]) -> list[tuple[int, int]]:
    nonempty = sorted((start, end) for start, end in ranges if end > start)
    merged: list[list[int]] = []
    for start, end in nonempty:
        if not merged or start > merged[-1][1]:
            merged.append([start, end])
        else:
            merged[-1][1] = max(merged[-1][1], end)
    return [(start, end) for start, end in merged]
