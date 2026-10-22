"""Splitting: the engine's cut of a unit over the line limit that holds code, into parts that each fit the limit.

A unit is never cut where it stands, and a table or list over the limit continues through its parts. A unit over the
limit that holds code, such as one long example, would otherwise stay whole in a file over the limit, so after the
repairs the engine splits it as a declared restructure with no model call. A unit is a chain of blocks each binding
the next (``units``), so cuts fall only at safe points:

- after a code block, before the list or table of its parameters, never after a heading or after a paragraph that
  introduces what follows it, or
- inside a code block, before a line that begins a top-level statement, at the block's least indentation, after a
  blank line first, then after any blank line, then before any top-level line, and only when none of those fits, at
  any line of the block's content.

A cut leaves at least half the limit before it when such a cut fits, so parts stay few. A cut inside a fence closes
the fence at the end of the part before it and opens it again, with the same opening line and info string, at the
start of the part after it, so each part is a whole code block a reader can copy. Nothing else is added or changed:
the parts, with the fence lines a cut added taken out, are the unit's lines in order, without the blank lines that end
the unit. Each part ends with one line ending, and its lines, blank lines at its end left out, fit the limit.

A unit holding no code block, one within the limit, or one with no cut that makes every part fit has no split, so it
stays whole. The split is a function of the unit's text and the limit alone, so verification splits again and
compares.
"""

import re

from .markdown import blocks

FENCE = re.compile(r"( {0,3})(`{3,}|~{3,})")


def _rows(text):
    """A text's lines without the blank lines that end it."""

    rows = text.split("\n")
    while rows and not rows[-1].strip():
        rows.pop()
    return rows


def _code_block(block):
    return block["kind"] in ("fence", "code") or (block["kind"] == "paragraph" and block.get("code_only"))


def _layout(rows):
    """Each code block's content rows as (first, last, fence), ``fence`` the opening row and closing marker of a fenced
    block or None for indented code, and the rows where a block starts right after a code block."""

    text = "".join(row + "\n" for row in rows)
    found, starts, previous = [], set(), None
    for block in blocks(text.encode("utf-8")):
        first = block["line"]
        if previous is not None and _code_block(previous):
            starts.add(first)
        previous = block
        if block["kind"] not in ("fence", "code"):
            continue
        last = min(first + block["lines"], len(rows)) - 1
        while last > first and not rows[last].strip():
            last -= 1
        if block["kind"] == "code":
            found.append((first, last, None))
            continue
        opening = FENCE.match(rows[first])
        marker = opening.group(1) + opening.group(2) if opening else "```"
        closed = bool(block.get("closed", True)) and last > first
        found.append((first + 1, last - 1 if closed else last, (rows[first], marker)))
    return found, starts


def _within(code, row):
    """The code block whose content holds a row after its first content row, or None: a cut may fall before it."""

    return next((item for item in code if item[0] < row <= item[1]), None)


def _build(rows, code, start, end):
    """One part's rows: the unit's rows from ``start`` up to ``end``, inside the fence lines its cuts add."""

    body = rows[start:end]
    opened = _within(code, start)
    closed = _within(code, end) if end < len(rows) else None
    if opened is not None and opened[2] is not None:
        body = [opened[2][0], *body]
    if closed is not None and closed[2] is not None:
        body = [*body, closed[2][1]]
    return body


def _count(body):
    """A part's lines, blank lines at its end left out."""

    size = len(body)
    while size and not body[size - 1].strip():
        size -= 1
    return size


def _rank(rows, code, starts, cut):
    """How safe a cut before a row is: 0 between blocks, or after a blank line before a top-level line; 1 after a
    blank line or before a top-level line; 2 at any other row of code; None where no cut may fall."""

    block = _within(code, cut)
    if block is None:
        return 0 if cut in starts else None
    first, last, _fence = block
    least = min(len(row) - len(row.lstrip()) for row in rows[first:last + 1] if row.strip())
    top = bool(rows[cut].strip()) and len(rows[cut]) - len(rows[cut].lstrip()) == least
    blank = not rows[cut - 1].strip()
    if top and blank:
        return 0
    return 1 if top or blank else 2


def parts(text, limit):
    """The parts of a unit's LF text, each within ``limit`` lines, or None when the unit has no split."""

    rows = _rows(text)
    if not rows:
        return None
    code, starts = _layout(rows)
    if not code or _count(rows) <= limit:
        return None
    cuts, start = [], 0
    while _count(_build(rows, code, start, len(rows))) > limit:
        ranked = [(cut, _rank(rows, code, starts, cut)) for cut in range(start + 1, len(rows))
                  if _count(_build(rows, code, start, cut)) <= limit]
        ranked = [(cut, rank) for cut, rank in ranked if rank is not None]
        if not ranked:
            return None
        chosen = None
        for worst in (0, 1, 2):
            found = [cut for cut, rank in ranked if rank <= worst and cut - start >= limit // 2]
            if found:
                chosen = max(found)
                break
        start = chosen if chosen is not None else max(cut for cut, _rank_value in ranked)
        cuts.append(start)
    bounds = [0, *cuts, len(rows)]
    return ["".join(row + "\n" for row in _build(rows, code, a, b)) for a, b in zip(bounds, bounds[1:])]


def joined(pieces, text):
    """Whether parts give a unit's text back: with the fence lines their cuts added taken out, their rows are the
    unit's rows in order, without the blank lines that end it."""

    rows = _rows(text)
    code, _starts = _layout(rows)
    start = 0
    for piece in pieces:
        if not piece.endswith("\n"):
            return False
        body = piece[:-1].split("\n")
        opened = _within(code, start)
        if opened is not None and opened[2] is not None:
            if body[:1] != [opened[2][0]]:
                return False
            body = body[1:]
        end = start + len(body)
        closing = _within(code, end - 1) if body else None
        if (closing is not None and closing[2] is not None and body[-1] == closing[2][1]
                and rows[start:end - 1] == body[:-1]):
            body, end = body[:-1], end - 1
        if rows[start:end] != body:
            return False
        start = end
    return start == len(rows)
