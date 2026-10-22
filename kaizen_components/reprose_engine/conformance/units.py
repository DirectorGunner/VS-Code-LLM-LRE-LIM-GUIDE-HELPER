"""Units: Markdown blocks closed by their dependencies, the smallest pieces conformance places.

A unit is never cut. A heading binds to the block after it, so a run of headings binds to the first content after
them; a paragraph ending in a colon binds to the list, table or code block after it; and a code block or a code-only
paragraph binds to a list or table right after it, as a signature to its parameters. Nested lists already stay with
their item inside a list block.

A unit whose lines pass the limit is oversized. An oversized unit that ends in a table or a list carries parts, the
only legal cuts inside a unit: a table's first part runs through its first body row and each later part is one body
row, which render continues under the table's header and delimiter rows; a list's first part runs through its first
top-level item and each later part is one item. A unit of any other kind stays whole where it stands. When one that
holds code is still over the limit after its repairs, the engine splits it as a declared restructure at safe points
(``splitting``), with no model call, and verification splits it again and compares.

Each unit records its kind (that of its last block), byte range, lines, SHA-256, its blocks, the headings it sits
under (data for proposals and review, never copied into an output) and each code block it holds with its range, fence
label and whether a fence closes it. Lines leave out the blank lines that end a range, since an output carries them
only between units. The inventory numbers units across a campaign and classifies their code.
"""

from .contracts import lines, sha

# What a paragraph ending in a colon introduces, and what a code block or code-only paragraph describes.
INTRODUCED = ("list", "table", "fence", "code")
PARAMETERS = ("list", "table")


def content_lines(raw):
    """Physical lines without the blank lines that end a range."""

    return lines(raw.rstrip(b" \t\r\n"))


def _binds(block, following):
    """Whether a block binds the block right after it into its unit."""

    if block["kind"] == "heading":
        return True
    if block["kind"] == "paragraph" and block["colon"]:
        return following["kind"] in INTRODUCED
    if block["kind"] in ("fence", "code") or (block["kind"] == "paragraph" and block["code_only"]):
        return following["kind"] in PARAMETERS
    return False


def _code(block):
    """A code block's range, fence label and whether a fence closes it."""

    return {"start": block["start"], "end": block["end"], "fenced": block["kind"] == "fence",
            "language": block.get("language", ""), "closed": block.get("closed", True)}


def _parts(raw, start, last):
    """The parts of an oversized unit ending in a table with body rows or a list with items, else none."""

    pieces = last["rows"] if last["kind"] == "table" else last["items"] if last["kind"] == "list" else []
    if len(pieces) < 2:
        return []
    bounds = [(start, pieces[0][1]), *((a, b) for a, b in pieces[1:])]
    return [{"start": a, "end": b, "lines": content_lines(raw[a:b]), "sha256": sha(raw[a:b])} for a, b in bounds]


def units(raw, blocks, max_lines):
    """The units of one Markdown file's blocks, in order, covering every byte."""

    result, index = [], 0
    while index < len(blocks):
        members = [index]
        while members[-1] + 1 < len(blocks) and _binds(blocks[members[-1]], blocks[members[-1] + 1]):
            members.append(members[-1] + 1)
        first, last = blocks[members[0]], blocks[members[-1]]
        body = raw[first["start"]:last["end"]]
        unit = {"kind": last["kind"], "start": first["start"], "end": last["end"], "lines": content_lines(body),
                "sha256": sha(body), "blocks": members,
                "ancestry": [{"level": blocks[i]["level"], "text": blocks[i]["text"]} for i in first["ancestry"]],
                "code": [_code(blocks[i]) for i in members if blocks[i]["kind"] in ("fence", "code")]}
        unit["oversized"] = unit["lines"] > max_lines
        unit["parts"] = _parts(raw, first["start"], last) if unit["oversized"] else []
        result.append(unit)
        index = members[-1] + 1
    return result
