"""Clutter: the residue a documentation export leaves, which the engine removes itself with no model call.

A documentation site exported to Markdown keeps text its pages showed around the content, and authoring rewords it
rather than dropping it, so a model would read it in every file. Each of these is a declared operation of the engine,
recorded with its source line and reason, which review sees:

- ``anchor``: the first line of a paragraph right below a heading that holds the heading's words and anchor words and
  nothing else, such as ``Section titled “Permissions”`` from a site's heading anchors, or a rewording of it, such as
  ``Anchor for the “Permissions” section``, ``Section named “Permissions”`` or ``This section is titled
  “Permissions”``, or such a label read as a setext heading, as when a line of one dash follows it. At least one
  anchor word is not a heading word, and the heading's words stand in quotation marks, the line holds a word only a
  label uses, such as "titled", or it is the heading's words followed by "section"; or the line is one anchor word, a
  colon and the heading's words alone, such as ``Heading: Permissions``. So prose and a heading of its own, such as
  ``### Section options`` below ``### OPTIONS``, stay. A content template rule keeps an exported label out of
  authoring, so it reaches conformance as the export wrote it; the rewordings are those authoring wrote before that
  rule, which campaigns' authored files still hold.
- ``duplicate_heading``: a heading right below a heading with the same words, an anchor line between them aside, such
  as ``### CrabNebula DevTools`` under ``## CrabNebula DevTools``. The first stays.
- ``code_copy``: the first line of a paragraph that copies the fenced code block above it, flattened onto one line,
  as an export writes after each block it renders, or such a line read as a setext heading, as when a list number the
  export broke follows it. The ``fence_copy`` kind finds it (``classification/matchers.py``), and a content template
  rule with that kind keeps it out of authoring, so it reaches conformance as exported. The block stays.
- ``open_when``, ``context`` and ``breadcrumb``: a one-line paragraph at the top of a source, below its headings,
  anchors and publication marker, that holds an "Open when" sentence, a generated "Context:" line or a breadcrumb
  (two or more links with nothing but separators between them) whose link texts name only words of the file's path,
  the skill's name, its root folder, included, which the path, router and catalog say already. A line holding one
  link is content, and a breadcrumb that names more than the path, such as a module path, stays for review to judge.
- footer retirements: the units from a thematic break to the end of a Markdown source, holding no code, that the
  ends of three or more sources repeat byte for byte, such as a site's rule, copyright line and sponsor links. A
  source none of whose other units would stay keeps them, and repeated end units with no thematic break before them,
  such as the same closing paragraph of several tool pages, stay as content.

Each removal names its unit, the source line's 0-based number (``at``) and its text. Lines are physical lines of the
source's bytes as the inventory holds them; a file's blocks come from the inventory.

The anchor words, the quotation forms, the label slack, the top-line starts, the breadcrumb separators, the staging
marker line and the footer thresholds are the content templates' (``common/document_clutter.toml``); the Markdown
link and HTML anchor forms stay here.
"""

import re

from ..classification.matchers import fence_copy_lines
from . import templates
from .contracts import checked, lf
from .markdown import physical_lines

WORDS = re.compile(r"[^\W_]+")
LINK = re.compile(r"(?<!!)\[[^\]]*\](?:\([^)]*\)|\[[^\]]*\])")
ANCHOR = re.compile(r"<a\s[^<>]*>\s*</a>", re.IGNORECASE)
LINK_TEXT = re.compile(r"(?<!!)\[([^\]]*)\]")
REASONS = {
    "anchor": "A documentation site's heading anchor label; the heading above it says the same.",
    "duplicate_heading": "A heading right below a heading with the same words repeats it.",
    "code_copy": "A copy of the code block above it, flattened onto one line; the block holds the code.",
    "open_when": "An \"Open when\" line; the router and catalog say when to open the file.",
    "context": "A generated \"Context:\" line; the path says where the file sits.",
    "breadcrumb": "A breadcrumb of links alone; the path and routers give the file's place.",
}
FOOTER_REASON = "Site footer: the ends of {count} source files repeat it."


def words(value):
    """A text's words, case folded."""

    return WORDS.findall(value.casefold())


def label(heading, line):
    """Whether a line is an anchor label of the heading text above it: the heading's words and anchor words alone,
    with the heading's words in quotation marks, a word only a label uses, such as "titled", or the heading's words
    followed by "section" and nothing else; or one anchor word that is not a heading word, a colon and the heading's
    words alone."""

    found, held = words(line), words(heading)
    if not held or len(line.strip()) > len(heading.strip()) + templates.number("common.document_clutter.label_slack"):
        return False
    markers = templates.word_set("common.document_clutter.anchor_markers")
    colon = templates.pattern("common.document_clutter.heading_colon").fullmatch(line)
    if colon and colon.group(1).casefold() in markers - set(held) and words(colon.group(2)) == held:
        return True
    quoted = [words(next(group for group in match.groups() if group is not None))
              for match in templates.pattern("common.document_clutter.quoted").finditer(line)]
    filler = markers | templates.word_set("common.document_clutter.filler_words")
    label_only = templates.word_set("common.document_clutter.label_only_words")
    suffixed = any(found == [*held, suffix] for suffix in templates.words("common.document_clutter.label_suffixes"))
    return (bool(found) and set(held) <= set(found) and set(found) <= set(held) | filler
            and bool(set(found) & (markers - set(held)))
            and (held in quoted or bool(set(found) & (label_only - set(held))) or suffixed))


def top_kind(line):
    """The removal kind of a top-of-file line: ``open_when``, ``context``, ``breadcrumb`` or None."""

    value = line.strip()
    for start, kind in templates.mapping("common.document_clutter.top_line_starts").items():
        if value.startswith(start):
            return kind
    if len(LINK.findall(value)) >= templates.number("common.document_clutter.breadcrumb_links") and not (
            templates.pattern("common.document_clutter.breadcrumb_text").search(ANCHOR.sub("", LINK.sub("", value)))):
        return "breadcrumb"
    return None


def staging_marker(line):
    """Whether a line is one an earlier staging step wrote into a reference: the publication marker, or in a page it
    split, the line naming the file the part came from."""

    return (templates.pattern("common.staging_lines.marker").fullmatch(line) is not None
            or templates.pattern("common.staging_lines.part").fullmatch(line) is not None)


def anchors_only(line):
    """Whether a line holds HTML anchors and nothing else."""

    return ANCHOR.search(line) is not None and not ANCHOR.sub("", line).strip()


def _one_line(block, contents):
    """Whether a block's construct is one line, blank lines after it aside."""

    return all(not contents[number].strip() for number in range(block["line"] + 1, block["line"] + block["lines"])
               if number < len(contents))


def anchor_line(blocks, contents, index):
    """Whether block ``index`` is a paragraph right below a heading whose first line is that heading's anchor label,
    or such a label read as a setext heading, as when a line of one dash, an empty list item in the page, follows it.
    A heading written with ``#`` marks is a heading of its own."""

    block = blocks[index]
    shaped = block["kind"] == "paragraph" or (block["kind"] == "heading" and block.get("setext", False))
    return (shaped and index > 0 and blocks[index - 1]["kind"] == "heading"
            and label(blocks[index - 1]["text"], contents[block["line"]]))


def duplicate(blocks, contents, index):
    """Whether block ``index`` is a heading right below a heading with the same words, an anchor line between them
    aside. The anchor line must be one line, so nothing but the label stands between them."""

    block = blocks[index]
    if block["kind"] != "heading" or index == 0:
        return False
    above = index - 1
    if anchor_line(blocks, contents, above) and _one_line(blocks[above], contents):
        above -= 1
    return above >= 0 and blocks[above]["kind"] == "heading" and words(blocks[above]["text"]) == words(block["text"])


def code_copies(contents):
    """The numbers of the physical lines that copy the fenced code block above them."""

    return set(fence_copy_lines(contents))


def code_copy(blocks, copies, index):
    """Whether block ``index`` is a paragraph whose first line is one of ``copies``, or such a line read as a setext
    heading."""

    block = blocks[index]
    shaped = block["kind"] == "paragraph" or (block["kind"] == "heading" and block.get("setext", False))
    return shaped and block["line"] in copies


def _owner(source):
    """The unit holding each block, by block index."""

    return {index: unit for unit in source["units"] for index in unit["blocks"]}


def _removal(unit, contents, line, kind):
    return {"unit": unit["id"], "line": contents[line].rstrip(" \t"), "kind": kind, "reason": REASONS[kind],
            "at": line}


def _lines(source, contents, retired, skill):
    """One Markdown source's removals of anchor labels, duplicate headings, code block copies and top-of-file lines;
    ``skill`` is the skill's name, the root folder of every path."""

    blocks, owner, found, copies = source["blocks"], _owner(source), [], code_copies(contents)
    for index, block in enumerate(blocks):
        unit = owner.get(index)
        if unit is None or unit["id"] in retired:
            continue
        if anchor_line(blocks, contents, index):
            found.append(_removal(unit, contents, block["line"], "anchor"))
        elif duplicate(blocks, contents, index):
            found.append(_removal(unit, contents, block["line"], "duplicate_heading"))
        elif code_copy(blocks, copies, index):
            found.append(_removal(unit, contents, block["line"], "code_copy"))
    for index, block in enumerate(blocks):
        unit = owner.get(index)
        if block["kind"] in ("front_matter", "heading") or anchor_line(blocks, contents, index):
            continue
        if block["kind"] == "html" and anchors_only(contents[block["line"]]) and _one_line(block, contents):
            continue
        if block["kind"] == "blockquote" and staging_marker(contents[block["line"]].strip()):
            continue
        kind = top_kind(contents[block["line"]]) if block["kind"] == "paragraph" else None
        if kind is None or unit is None or not _one_line(block, contents):
            break
        # A breadcrumb leaves only when its links name nothing the path does not, such as a module path that says more.
        crumbs = [word for text in LINK_TEXT.findall(contents[block["line"]]) for word in words(text)]
        if kind == "breadcrumb" and not set(crumbs) <= set(words(f"{skill}/{source['path']}")):
            break
        if unit["id"] not in retired:
            found.append(_removal(unit, contents, block["line"], kind))
    return found


def _footers(sources):
    """The footer units of each Markdown source, by unit ID, with the count of sources whose ends repeat them."""

    ends = {}
    for source in sources:
        raw, run = source["raw"], []
        for unit in reversed(source["units"]):
            if unit["code"] or unit["kind"] == "front_matter" or len(run) == templates.number(
                    "common.document_clutter.footer_units"):
                break
            run.append((unit, lf(raw[unit["start"]:unit["end"]]).decode("utf-8").strip()))
        ends[source["path"]] = run
    holders = {}
    for path, run in ends.items():
        for _unit, key in run:
            holders.setdefault(key, set()).add(path)
    found = {}
    for source in sources:
        tail = []
        for unit, key in ends[source["path"]]:
            if not key or len(holders[key]) < templates.number("common.document_clutter.footer_sources"):
                break
            tail.append((unit, len(holders[key])))
        # A footer starts at a thematic break, as a site separates its footer from the page.
        rules = [index for index, (unit, _count) in enumerate(tail) if unit["kind"] == "rule"]
        tail = tail[:rules[-1] + 1] if rules else []
        if tail and len(tail) < len([unit for unit in source["units"] if unit["kind"] != "front_matter"]):
            found.update({unit["id"]: count for unit, count in tail})
    return found


def operations(inventory):
    """The engine's removals and retirements of export residue over a sealed inventory, in source order."""

    from .inventory import source_bytes

    checked(inventory, "inventory")
    sources: list[dict] = [{**source, "raw": source_bytes(source)} for source in inventory["sources"]
                           if source["role"] == "markdown"]
    footers = _footers(sources)
    retirements = []
    for source in sources:
        for unit in source["units"]:
            if unit["id"] in footers:
                retirements.append({"target": unit["id"], "kind": "content",
                                    "reason": FOOTER_REASON.format(count=footers[unit["id"]])})
    removals = []
    for source in sources:
        removals += _lines(source, physical_lines(source["raw"])[1], footers, inventory["skill"])
    return {"removals": removals, "retirements": retirements}
