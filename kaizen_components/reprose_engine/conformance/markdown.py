"""Markdown blocks: the byte-exact structure conformance cuts, moves and checks.

markdown-it-py parses CommonMark with tables. Every top-level construct is one block: front matter, a heading, a
paragraph, a list with its top-level item ranges, a fenced code block with its language, an indented code block, a
table with its header, delimiter and body row ranges, an HTML block, a blockquote, a thematic break, and a run of link
reference definitions. A block runs from its first line to the next block's first line, so blank lines belong to the
block before them, the first block also holds any byte order mark and leading blank lines, and every byte of a file
belongs to exactly one block. Item, row and definition ranges partition their block the same way.

Ranges are byte offsets into the file. ``line`` is the 0-based physical line where a block's construct starts, and
``lines`` counts the physical lines of its range. Heading ancestry is data only: each block names the heading blocks it
sits under, and nothing copies a heading into another file.
"""

import re

from markdown_it import MarkdownIt

from .contracts import Failure, require, text

KINDS = ("front_matter", "heading", "paragraph", "list", "fence", "code", "table", "html", "blockquote", "rule",
         "definitions", "blank")
# The block each top-level opening or self-contained token starts.
TOP = {"heading_open": "heading", "paragraph_open": "paragraph", "bullet_list_open": "list",
       "ordered_list_open": "list", "fence": "fence", "code_block": "code", "table_open": "table",
       "html_block": "html", "blockquote_open": "blockquote", "hr": "rule", "definition": "definitions"}
TERMINATOR = re.compile(rb"\r\n|\r|\n")
FRONT_OPEN = re.compile(r"---[ \t]*")
FRONT_CLOSE = re.compile(r"(?:---|\.\.\.)[ \t]*")
BOM = b"\xef\xbb\xbf"


def parser():
    """The one parser configuration: CommonMark with tables, link reference definitions kept as tokens."""

    return MarkdownIt("commonmark", {"inline_definitions": True}).enable("table")


def physical_lines(raw):
    """Each physical line's start offset and its text without the terminator; text after the last terminator is one
    more line, and a byte order mark belongs to no line."""

    text(raw)
    position = len(BOM) if raw.startswith(BOM) else 0
    offsets, contents = [], []
    for match in TERMINATOR.finditer(raw, position):
        offsets.append(position)
        contents.append(raw[position:match.start()].decode("utf-8"))
        position = match.end()
    if position < len(raw):
        offsets.append(position)
        contents.append(raw[position:].decode("utf-8"))
    return offsets, contents


def front_matter_lines(contents):
    """How many lines front matter holds: a first line of three dashes through a closing line of three dashes or
    dots, or none."""

    if contents and FRONT_OPEN.fullmatch(contents[0]):
        for index in range(1, len(contents)):
            if FRONT_CLOSE.fullmatch(contents[index]):
                return index + 1
    return 0


def _closing(token, first, last, contents):
    """Whether a fence ends with its own closing line rather than at the end of the file."""

    marker = re.compile(r" {0,3}" + re.escape(token.markup[0]) + "{" + str(len(token.markup)) + r",}[ \t]*")
    return last - first >= 2 and bool(marker.fullmatch(contents[last - 1]))


def _code_only(inline):
    """Whether a paragraph holds only code spans and the space between them."""

    children = inline.children or []
    return any(child.type == "code_inline" for child in children) and all(
        child.type in ("code_inline", "softbreak", "hardbreak") or (child.type == "text" and not child.content.strip())
        for child in children)


def _inner(tokens, index, kind):
    """The first lines of a list's top-level items or of a table's rows."""

    lines = []
    for token in tokens[index + 1:]:
        if token.level == 0:
            break
        if (kind == "list" and token.type == "list_item_open" and token.level == 1) or (
                kind == "table" and token.type == "tr_open"):
            lines.append(token.map[0])
    return lines


def _data(tokens, index, kind, contents):
    token = tokens[index]
    first, last = token.map
    if kind == "heading":
        return {"level": int(token.tag[1]), "text": tokens[index + 1].content.strip(),
                "setext": token.markup in ("=", "-")}
    if kind == "paragraph":
        inline = tokens[index + 1]
        return {"colon": inline.content.rstrip().endswith(":"), "code_only": _code_only(inline)}
    if kind == "list":
        return {"ordered": token.type == "ordered_list_open", "items": _inner(tokens, index, kind)}
    if kind == "fence":
        info = token.info.strip()
        return {"language": info.split()[0] if info else "", "info": info,
                "closed": _closing(token, first, last, contents)}
    if kind == "table":
        return {"rows": _inner(tokens, index, kind)}
    if kind == "definitions":
        meta = token.meta
        return {"definitions": [{"line": first, "label": meta["label"], "id": meta["id"], "url": meta["url"],
                                 "title": meta["title"]}]}
    return {}


def _ranges(lines, end_line, at, start):
    """Byte ranges from each first line to the next, the last to the end line; the first starts at the block."""

    bounds = list(lines) + [end_line]
    ranges = [[at(a), at(b)] for a, b in zip(bounds, bounds[1:])]
    if ranges:
        ranges[0][0] = start
    return ranges


def blocks(raw):
    """The blocks of one Markdown file in order, covering every byte."""

    offsets, contents = physical_lines(raw)
    held = front_matter_lines(contents)
    # Front matter lines reach the parser blank, so every line number stays the file's own.
    source = "".join(("" if number < held else line) + "\n" for number, line in enumerate(contents))
    starts = [[0, "front_matter", {}]] if held else []
    tokens = parser().parse(source)
    for index, token in enumerate(tokens):
        if token.level or token.nesting < 0:
            continue
        kind = TOP.get(token.type)
        if kind is None or token.map is None:
            raise Failure("markdown_token", token.type)
        data = _data(tokens, index, kind, contents)
        if kind == "definitions" and starts and starts[-1][1] == "definitions":
            starts[-1][2]["definitions"] += data["definitions"]
            continue
        starts.append([token.map[0], kind, data])
    total = len(offsets)

    def at(line):
        return offsets[line] if line < total else len(raw)

    if not starts:
        # Space alone, or a byte order mark alone, is one blank block.
        return [{"kind": "blank", "start": 0, "end": len(raw), "line": 0, "lines": total, "ancestry": []}][:bool(raw)]
    result, open_headings = [], []
    for position, (line, kind, data) in enumerate(starts):
        following = starts[position + 1][0] if position + 1 < len(starts) else total
        start, end = (0 if position == 0 else at(line)), at(following)
        block = {"kind": kind, "start": start, "end": end, "line": line,
                 "lines": following - (0 if position == 0 else line)}
        if kind == "list":
            data["items"] = _ranges(data["items"], following, at, start)
        elif kind == "table":
            rows = data.pop("rows")
            parts = _ranges([rows[0], rows[0] + 1, *rows[1:]], following, at, start)
            data.update(header=parts[0], delimiter=parts[1], rows=parts[2:])
        elif kind == "definitions":
            for item, (item_start, item_end) in zip(data["definitions"], _ranges(
                    [item["line"] for item in data["definitions"]], following, at, start)):
                item.update(start=item_start, end=item_end)
        if kind == "heading":
            while open_headings and result[open_headings[-1]]["level"] >= data["level"]:
                open_headings.pop()
        block.update(data, ancestry=list(open_headings))
        if kind == "heading":
            open_headings.append(position)
        result.append(block)
    require(all(a["end"] == b["start"] for a, b in zip(result, result[1:])) and result[-1]["end"] == len(raw),
            "partition", "Markdown blocks must cover every byte once")
    return result
