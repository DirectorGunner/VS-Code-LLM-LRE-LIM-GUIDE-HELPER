"""Navigation: the anchors and links of Markdown files, where links point after their files move, and whether every
reference is reachable.

A file answers to the fragments GitHub gives it: each heading's slug (lowercase, punctuation dropped, spaces to
hyphens, the second of a slug numbered ``-1``) and each explicit HTML ``id`` or ``name``. Front matter is never a
heading.

Rendering places source text in outputs as segments: a whole unit, a part of one, or a part a restructure declares,
each with the source range it comes from, the source lines a removal took and its text after removals and repairs.
``relocation`` maps every source file and fragment to the output and fragment that now hold it: a file goes to the
output of its first placed segment, a heading to the same heading in its output (by order within its segment, or by
its text when a repair changed the count), an explicit anchor to the output holding it, and an anchor on a removed
line to its output's top. ``rewrite`` then points each local link destination of a segment, inline or in a reference
definition, at its target's new place, relative to the segment's output and keeping its query, and leaves external,
absolute, escaping and unmoved destinations as they are. Code spans and code and HTML blocks are never touched, and
the parser must read exactly the intended destinations afterwards, or the rewrite refuses.

``check`` reads a whole candidate: every local link, image and reference definition resolves to a file, a fragment
to an anchor of a Markdown target, a catalog route to a file below the catalog's owner (``catalog.owner``: its skill
root for a catalog directly in ``references``, otherwise its own area), and every Markdown
file of a skill root's reference tree is reachable from that root's ``SKILL.md`` through links and catalogs. A file
kept whole holds its source's bytes, which no operation changes, so it answers only for what the candidate breaks: a
link of it that resolved in the source must still resolve, and it is no reference that must be reachable. ``broken``
gives the source audit the links a source file already breaks, so a declared repair fixes them before the check.
"""

import functools
import json
import posixpath
import re
from collections import Counter
from urllib.parse import quote, unquote, urlsplit

from markdown_it.common.utils import unescapeAll

from . import catalog, inventory
from .contracts import Failure, lf, require, text
from .markdown import front_matter_lines, parser, physical_lines

SLUG_DROP = re.compile(r"[^\w\- ]")
EXPLICIT = re.compile(r"""<[A-Za-z][\w-]*\s[^<>]*?\b(?:id|name)\s*=\s*["']([^"']+)["']""")
HTML_ROUTE = re.compile(r"""<[A-Za-z][\w-]*\s[^<>]*?\b(?:href|src)\s*=\s*["']([^"']+)["']""")
DEFINITION = re.compile(r" {0,3}\[(?:[^\]\\]|\\.)+\]:[ \t]*(?:\n[ \t]*)?(<[^<>\n]*>|\S+)")
BLANK = re.compile(r"\n[ \t]*\n")
REFERENCE = re.compile(r"u([1-9][0-9]*)(?:\.([1-9][0-9]*)|-r([1-9][0-9]*))?")
# Blocks whose text holds no Markdown link.
OPAQUE = ("fence", "code_block", "html_block")
SAFE_PATH = "/.-_~!$&'*+,;=:@"
SAFE_FRAGMENT = "-_.~"
PROBE = "navigation-probe-"


def slug(value):
    """A heading's fragment as GitHub derives it."""

    return SLUG_DROP.sub("", value.lower()).replace(" ", "-")


@functools.lru_cache(maxsize=1)
def _parser():
    return parser()


@functools.lru_cache(maxsize=16)
def _closing(run):
    return re.compile(r"(?<!`)" + "`" * run + r"(?!`)")


def _tokens(value):
    """The tokens of LF text, its front matter reaching the parser blank as ``markdown.blocks`` reads it."""

    lines = value.split("\n")
    held = front_matter_lines(lines)
    return _parser().parse("\n".join("" if number < held else line for number, line in enumerate(lines)))


def _text(raw):
    return text(lf(raw))


def _plain(inline):
    """A heading's text as it reads, without markup."""

    parts = []
    for child in inline.children or []:
        if child.type in ("text", "code_inline"):
            parts.append(child.content)
        elif child.type in ("softbreak", "hardbreak"):
            parts.append("\n")
    return "".join(parts)


def _marks(tokens):
    """Each heading as ("heading", plain text, line) and each explicit id as ("id", id, line), in order."""

    found, line = [], 0
    for index, token in enumerate(tokens):
        if token.map:
            line = token.map[0]
        if token.type == "heading_open" and token.map:
            found.append(("heading", _plain(tokens[index + 1]), line))
        elif token.type == "html_block":
            found += [("id", match.group(1), line + token.content.count("\n", 0, match.start()))
                      for match in EXPLICIT.finditer(token.content)]
        elif token.type == "inline":
            current = line
            for child in token.children or []:
                if child.type in ("softbreak", "hardbreak"):
                    current += 1
                elif child.type == "html_inline":
                    found += [("id", match.group(1), current) for match in EXPLICIT.finditer(child.content)]
    return found


def _named(marks, seen):
    """Marks with each heading's slug, numbered with the counts ``seen`` keeps."""

    named = []
    for kind, value, line in marks:
        if kind == "heading":
            base = slug(value)
            count = seen.get(base, 0)
            seen[base] = count + 1
            named.append({"kind": kind, "name": f"{base}-{count}" if count else base, "text": value, "line": line})
        else:
            named.append({"kind": kind, "name": value, "text": None, "line": line})
    return named


def anchors(raw):
    """Every fragment a Markdown file answers to, with its kind, heading text and 0-based line."""

    return _named(_marks(_tokens(_text(raw))), {})


def resolve(origin, url):
    """Where a destination points from its file: ("external", None), ("absolute", url), ("escape", url) or
    ("local", (path, fragment))."""

    parts = urlsplit(url)
    if len(parts.scheme) > 1 or parts.netloc or url.startswith("//"):
        return "external", None
    path = unquote(parts.path)
    if parts.scheme or path.startswith("/") or "\\" in path:
        return "absolute", url
    target = posixpath.normpath(posixpath.join(posixpath.dirname(origin), path)) if path else origin
    if target == ".." or target.startswith("../"):
        return "escape", url
    return "local", (target, unquote(parts.fragment))


def _route(target, folder):
    """The relative route from a folder to a file, both below one root."""

    start, steps = folder.split("/") if folder else [], target.split("/")
    common = 0
    while common < len(start) and common < len(steps) - 1 and start[common] == steps[common]:
        common += 1
    return "/".join([".."] * (len(start) - common) + steps[common:])


def _starts(value):
    return [0] + [match.end() for match in re.finditer("\n", value)]


def _opaque(value, tokens):
    """The character ranges of code and HTML blocks."""

    starts, ranges = _starts(value), []
    for token in tokens:
        if token.type in OPAQUE and token.map:
            first, last = token.map
            ranges.append((starts[first], starts[last] if last < len(starts) else len(value)))
    return sorted(ranges)


def _destination(value, at):
    """The range of an inline destination starting at ``at``, angle brackets left out, or None."""

    index, size = at, len(value)
    while index < size and value[index] in " \t":
        index += 1
    if index < size and value[index] == "\n":
        index += 1
        while index < size and value[index] in " \t":
            index += 1
    if index < size and value[index] == "<":
        close = value.find(">", index + 1)
        if close <= index + 1 or "\n" in value[index + 1:close] or "<" in value[index + 1:close]:
            return None
        return index + 1, close
    start, depth = index, 0
    while index < size:
        char = value[index]
        if char == "\\" and index + 1 < size:
            index += 2
            continue
        if char == "(":
            depth += 1
        elif char == ")":
            if not depth:
                break
            depth -= 1
        elif char.isspace() or ord(char) < 32:
            break
        index += 1
    return (start, index) if index > start and not depth else None


def _scan(value, opaque):
    """The ranges of inline link and image destinations outside code spans and opaque blocks."""

    found, index, size, at = [], 0, len(value), 0
    while index < size:
        while at < len(opaque) and opaque[at][1] <= index:
            at += 1
        if at < len(opaque) and opaque[at][0] <= index:
            index = opaque[at][1]
            continue
        char = value[index]
        if char == "\\":
            index += 2
            continue
        if char == "`":
            end = index
            while end < size and value[end] == "`":
                end += 1
            blank = BLANK.search(value, end)
            limit = min(blank.start() if blank else size, opaque[at][0] if at < len(opaque) else size)
            close = _closing(end - index).search(value, end, limit)
            index = close.end() if close else end
            continue
        if value.startswith("](", index):
            span = _destination(value, index + 2)
            if span:
                found.append(span)
                index = span[1]
                continue
        index += 1
    return found


def _definitions(value, tokens):
    """The ranges of reference definition destinations at the start of their lines."""

    starts, found = _starts(value), []
    for token in tokens:
        if token.type == "definition" and token.map:
            first, last = token.map
            end = starts[last] if last < len(starts) else len(value)
            match = DEFINITION.match(value, starts[first], end)
            if match:
                start, stop = match.span(1)
                found.append((start + 1, stop - 1) if value[start] == "<" else (start, stop))
    return found


def _hrefs(tokens):
    """Every destination the parser reads, normalized: links, images and reference definitions."""

    found = []
    for token in tokens:
        if token.type == "definition":
            found.append(token.meta["url"])
        for child in token.children or []:
            if child.type == "link_open":
                found.append(child.attrGet("href"))
            elif child.type == "image":
                found.append(child.attrGet("src"))
    return found


def _normal(destination):
    return _parser().normalizeLink(unescapeAll(destination))


def _readable(value, tokens):
    """The scanned destination ranges the parser reads as destinations.

    Each range takes a numbered placeholder and the text is parsed once: a range whose placeholder the parser does not
    read, such as one after an escaped bracket or inside a code span the scan misjudged, is left alone.
    """

    spans, last = [], -1
    for start, end in sorted(_scan(value, _opaque(value, tokens)) + _definitions(value, tokens)):
        if start >= last:
            spans.append((start, end))
            last = end
    if not spans:
        return []
    require(PROBE not in value, "link_rewrite", "the text holds the navigation placeholder")
    pieces, cursor = [], 0
    for number, (start, end) in enumerate(spans):
        pieces.append(f"{value[cursor:start]}{PROBE}{number}")
        cursor = end
    read = set(_hrefs(_tokens("".join(pieces) + value[cursor:])))
    return [span for number, span in enumerate(spans) if f"{PROBE}{number}" in read]


def _retarget(origin, output, destination, moved):
    """A destination from ``origin`` pointing, from ``output``, where its target now is, or None to leave it."""

    if "\\" in destination:
        return None
    state, place = resolve(origin, destination)
    if state != "local" or place is None:
        return None
    target, fragment = place
    new = moved.get((target, fragment))
    if new is None and fragment and (target, "") in moved:
        new = (moved[(target, "")][0], fragment)
    path, new_fragment = new or (target, fragment)
    if resolve(output, destination) == ("local", (path, new_fragment)):
        return None
    route = "" if path == output and new_fragment else _route(path, posixpath.dirname(output))
    parts = urlsplit(destination)
    return (quote(route, safe=SAFE_PATH) + (f"?{parts.query}" if parts.query else "")
            + (f"#{quote(new_fragment, safe=SAFE_FRAGMENT)}" if new_fragment else ""))


def rewrite(value, origin, output, moved):
    """A segment's text from ``origin`` placed in ``output``, with each local destination pointing where its target
    now is, and each rewrite as (start, end, old, new) in the returned text."""

    tokens = _tokens(value)
    changes = []
    for start, end in _readable(value, tokens):
        old = value[start:end]
        new = _retarget(origin, output, old, moved)
        if new is not None and new != old:
            changes.append((start, end, old, new))
    if not changes:
        return value, []
    pieces, rewrites, cursor, shift = [], [], 0, 0
    expected = Counter(_hrefs(tokens))
    for start, end, old, new in changes:
        pieces.append(value[cursor:start] + new)
        rewrites.append((start + shift, start + shift + len(new), old, new))
        shift += len(new) - len(old)
        cursor = end
        expected[_normal(old)] -= 1
        expected[_normal(new)] += 1
    result = "".join(pieces) + value[cursor:]
    wanted = Counter({key: count for key, count in expected.items() if count})
    require(Counter(_hrefs(_tokens(result))) == wanted, "link_rewrite",
            f"{origin} in {output}: the parser does not read the rewritten destinations")
    return result, rewrites


def _order(segment):
    """A segment's place in its source: its unit's number and its part or restructure part number, and whether it is a
    restructure part."""

    match = REFERENCE.fullmatch(segment["ref"])
    if match is None:
        raise Failure("segment", segment["ref"])
    unit, part, piece = match.groups()
    return int(unit), int(part or piece or 0), piece is not None


def relocation(sources, segments):
    """Every source file and fragment mapped to the output and fragment holding it now.

    ``sources`` maps each source path to its bytes. Segments come in the order their outputs hold them, and each names
    its ``output``, ``source``, ``ref``, the source byte range it comes from (``start``, ``end``; a restructure part
    names its whole unit's), the 0-based source lines a removal took (``removed``) and its ``text`` after removals and
    repairs, None for a whole non-Markdown file.
    """

    moved, first, seen, marks, offsets = {}, {}, {}, {}, {}
    for segment in segments:
        source, output, order = segment["source"], segment["output"], _order(segment)
        if source not in first or order < first[source][0]:
            first[source] = order, output
        if segment["text"] is None:
            continue
        if source not in marks:
            marks[source] = anchors(sources[source])
            offsets[source] = physical_lines(sources[source])[0]
        produced = _named(_marks(_tokens(segment["text"])), seen.setdefault(output, {}))
        inside = [mark for mark in marks[source]
                  if segment["start"] <= offsets[source][mark["line"]] < segment["end"]]
        removed = set(segment["removed"])
        for mark in inside:
            if mark["line"] in removed and (source, mark["name"]) not in moved:
                moved[(source, mark["name"])] = output, ""
        ids = {mark["name"] for mark in produced if mark["kind"] == "id"}
        for mark in inside:
            if mark["kind"] == "id" and mark["name"] in ids and mark["line"] not in removed:
                moved.setdefault((source, mark["name"]), (output, mark["name"]))
        kept = [mark for mark in inside if mark["kind"] == "heading" and mark["line"] not in removed]
        made = [mark for mark in produced if mark["kind"] == "heading"]
        if len(kept) == len(made) and not order[2]:
            pairs = list(zip(kept, made))
        else:
            pairs, free = [], list(made)
            for mark in kept:
                match = next((item for item in free if item["text"] == mark["text"]), None)
                if match is not None:
                    free.remove(match)
                    pairs.append((mark, match))
        for old, new in pairs:
            moved.setdefault((source, old["name"]), (output, new["name"]))
    for source, (_order_key, output) in first.items():
        moved[(source, "")] = output, ""
    return moved


def _owner(path, roots):
    """The skill root whose reference tree holds a path, or None."""

    for root in sorted(roots, key=len, reverse=True):
        if path.startswith(f"{root}/references/" if root else "references/"):
            return root
    return None


def _finding(code, path, detail):
    return {"code": code, "path": path, "detail": detail}


def routes(raw):
    """Every destination one Markdown file's parser reads (links, images, reference definitions and HTML ``href`` and
    ``src`` routes), each with the 0-based line it sits on. The pipeline reads the reference paths that files kept
    whole link through it."""

    found, line = [], 0
    for token in _tokens(_text(raw)):
        if token.map:
            line = token.map[0]
        if token.type == "definition":
            found.append((token.meta["url"], line))
        elif token.type == "html_block":
            found += [(match.group(1), line + token.content.count("\n", 0, match.start()))
                      for match in HTML_ROUTE.finditer(token.content)]
        current = line
        for child in token.children or []:
            if child.type in ("softbreak", "hardbreak"):
                current += 1
            elif child.type == "link_open":
                found.append((child.attrGet("href"), current))
            elif child.type == "image":
                found.append((child.attrGet("src"), current))
            elif child.type == "html_inline":
                found += [(match.group(1), current) for match in HTML_ROUTE.finditer(child.content)]
    return found


def names(files):
    """A reader of the anchor names of each Markdown file among ``files``, each file read once; a file that does not
    decode answers to none."""

    read = {}

    def reader(path):
        if path not in read:
            try:
                read[path] = {mark["name"] for mark in anchors(files[path])}
            except Failure:
                read[path] = set()
        return read[path]

    return reader


def _problem(files, origin, url, fragments):
    """Why a destination of ``origin`` does not resolve among ``files``, as (code, detail), or None."""

    state, place = resolve(origin, url)
    if state in ("absolute", "escape"):
        return f"link_{state}", f"{url} leaves the skill"
    if place is None:
        return None
    target, fragment = place
    if target not in files:
        return "link_missing", f"{url} names no file"
    if fragment and target.lower().endswith(".md") and fragment not in fragments(target):
        return "anchor_missing", f"{url} names no anchor of {target}"
    return None


def broken(origin, files, fragments=None):
    """The local destinations of one Markdown file that its tree does not resolve, as (0-based line, reason).

    ``files`` maps every path of the tree, ``origin`` included, to its bytes; ``fragments`` is a ``names`` reader of
    the same tree, shared across the files of one audit.
    """

    fragments = fragments or names(files)
    found = []
    for url, line in routes(files[origin]):
        problem = _problem(files, origin, url, fragments)
        if problem is not None:
            found.append((line, problem[1]))
    return found


def check(files, roots, kept=None, before=None):
    """The link, anchor, catalog route and reachability findings of a candidate, with the counts behind them.

    ``files`` maps each candidate path to its bytes, ``roots`` lists the skill roots ("" for the main root). ``kept``
    maps each path the candidate keeps whole to its source path and ``before`` every source path to its bytes: no
    operation changes a kept file, so a link of one is reported only where it resolved in the source, and a kept file
    is no reference that must be reachable. A file that does not decode holds no link the check can read; verify
    reports its encoding.
    """

    kept, before = kept or {}, before or {}
    found, graph, links = [], {path: set() for path in files}, 0
    now, then = names(files), names(before)
    markdown_files = sorted(path for path in files if path.lower().endswith(".md"))
    for path in markdown_files:
        try:
            destinations = routes(files[path])
        except Failure:
            continue
        source = kept.get(path)
        for url, _line in destinations:
            state, place = resolve(path, url)
            if state == "local" and place is not None:
                links += 1
                if place[0] in files:
                    graph[path].add(place[0])
            problem = _problem(files, path, url, now)
            if problem is None or (source is not None and _problem(before, source, url, then) is not None):
                continue
            found.append(_finding(problem[0], path, problem[1]))
    for path in sorted(files):
        root = _owner(path, roots)
        if root is None or not inventory.catalog_file(posixpath.basename(path)):
            continue
        try:
            records = json.loads(text(files[path]))["topics"]
            require(isinstance(records, list) and all(isinstance(item, dict) for item in records), "catalog", path)
        except (ValueError, KeyError, TypeError):
            found.append(_finding("catalog_route", path, "a catalog holds a topics list of records"))
            continue
        base = catalog.owner(path)
        for record in records:
            if "file" not in record:
                continue
            route = record["file"]
            target = posixpath.normpath(posixpath.join(base, route)) if isinstance(route, str) else ""
            below = target.startswith(f"{base}/") if base else not target.startswith(("../", "/")) and target != ".."
            if not below or target not in files:
                found.append(_finding("catalog_route", path, f"{route!r} names no file below the catalog's owner"))
            else:
                graph[path].add(target)
    reached = set()
    pending = [f"{root}/SKILL.md" if root else "SKILL.md" for root in roots]
    while pending:
        current = pending.pop()
        if current in graph and current not in reached:
            reached.add(current)
            pending.extend(graph[current] - reached)
    for path in markdown_files:
        if path not in kept and _owner(path, roots) is not None and path not in reached:
            found.append(_finding("unreachable", path, "no link or catalog reaches it from its SKILL.md"))
    metrics = {"links": links, "edges": sum(map(len, graph.values())), "reachable": len(reached)}
    return sorted(found, key=lambda item: (item["path"], item["code"], item["detail"])), metrics
