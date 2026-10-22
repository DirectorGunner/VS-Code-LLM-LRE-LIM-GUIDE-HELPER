"""Render: the candidate a proposal makes, built only from source bytes and declared operations.

A model never recopies text. Each Markdown output is its segments in order: a whole unit, a part of an oversized unit
or a part a restructure declares, each after its removals and repairs and with its local link destinations pointing
where their targets now are (``navigation``). Around them render adds only what a reader of the output needs and the
source already held:

- a table part continued apart from the part before it repeats the table's header and delimiter rows, since a table
  without them is no table;
- a reference definition another unit of the source held is copied, after a blank line at the end, when a segment
  uses its label and the output does not hold it;
- where two segments that were not neighbours in their source would otherwise join, line endings separate them.

Nothing else is copied: no heading, list introduction or title. An output has no blank lines before its content and
ends with one line ending; it is UTF-8 with LF line endings and no byte order mark. A whole-file unit keeps its bytes
exactly. The skill profile generates the entrypoints, language selectors, catalogs, routers and template placeholders.

The candidate records, for each output, its pieces with their source ranges, edits and link rewrites, so verify can
rebuild every output from source bytes and declared operations alone, and the classes of change that made it:
``content`` (a repair or restructure), ``split``, ``merge``, ``move``, ``order``, ``rename``, ``navigation``
(removals, rewritten links, repeated headers and copied definitions) and ``newline``. The file map gives every source
unit the outputs holding it, and the required review items come from the review rules.
"""

import functools
import posixpath
import re

from markdown_it.common.utils import normalizeReference

from . import navigation
from . import proposal as operations
from .contracts import Failure, checked, lf, lines, require, seal, sha
from .inventory import source_bytes
from .markdown import parser, physical_lines

REFERENCE = re.compile(r"(u[1-9][0-9]*)(?:\.([1-9][0-9]*)|-r([1-9][0-9]*))?")
FULL = re.compile(r"\]\[([^\]]*[^\]\s][^\]]*)\]")
SHORTCUT = re.compile(r"\[([^\]]*[^\]\s][^\]]*)\](?:\[\])?(?![(:\[])")
LEADING = re.compile(r"\A(?:[ \t]*\n)+")
TRAILING = re.compile(r"\n[ \t\n]*\Z")
BLANK_END = re.compile(r"(?:\A|\n)[ \t]*\n\Z")
PLACED = ("unit", "part", "restructure")


def reference(ref):
    """A reference's unit ID, part number and restructure part number."""

    match = REFERENCE.fullmatch(ref)
    if match is None:
        raise Failure("reference", ref)
    uid, part, piece = match.groups()
    return uid, int(part) if part else None, int(piece) if piece else None


def apply(value, edits):
    """A text after its edits, each (start, end, replacement, ...) in the text's own positions."""

    for edit in sorted(edits, key=lambda item: (item[0], item[1]), reverse=True):
        value = value[:edit[0]] + edit[2] + value[edit[1]:]
    return value


def finish(value):
    """An output's text with no blank lines before its content and one line ending after it."""

    value = LEADING.sub("", value)
    if not value.strip():
        return ""
    value = TRAILING.sub("\n", value)
    return value if value.endswith("\n") else value + "\n"


def separator(value):
    """The line endings that keep a following block from joining the text before it."""

    if not value or BLANK_END.search(value):
        return ""
    return "\n" if value.endswith("\n") else "\n\n"


def restructured(text):
    """A restructure part's text as an output holds it: LF line endings and a final line ending."""

    value = lf(text.encode("utf-8")).decode("utf-8")
    return value if value.endswith("\n") else value + "\n"


def _labels(value):
    """The reference labels a text may use, in full, collapsed or shortcut form, normalized."""

    return {normalizeReference(match.group(1)) for pattern in (FULL, SHORTCUT) for match in pattern.finditer(value)}


@functools.lru_cache(maxsize=1)
def _parser():
    return parser()


def _defined(value):
    """The reference definitions a text holds: normalized label to normalized destination."""

    return {token.meta["id"]: token.meta["url"] for token in _parser().parse(value) if token.type == "definition"}


class _Render:
    """One proposal rendered over one inventory."""

    def __init__(self, inventory, proposal):
        self.proposal = proposal
        self.changes, self.pieces, self.removed = operations.edits(inventory, proposal)
        self.raws = {source["path"]: source_bytes(source) for source in inventory["sources"]}
        self.sources = {source["path"]: source for source in inventory["sources"]}
        self.owner = {unit["id"]: source["path"] for source in inventory["sources"] for unit in source["units"]}
        self.units = {unit["id"]: unit for source in inventory["sources"] for unit in source["units"]}
        self.retired = set()
        for item in proposal["retirements"]:
            target = item["target"]
            self.retired.update([unit["id"] for unit in self.sources[target]["units"]] if target in self.sources
                                else [target])
        self._offsets = {}

    def offsets(self, path):
        if path not in self._offsets:
            self._offsets[path] = physical_lines(self.raws[path])[0]
        return self._offsets[path]

    def segment(self, output, ref):
        """A segment before its links are rewritten: its source range, edits, removed lines and text."""

        uid, part, piece = reference(ref)
        path, unit = self.owner[uid], self.units[uid]
        raw = self.raws[path]
        base = {"output": output, "source": path, "ref": ref, "unit": uid}
        if unit["kind"] == "file":
            return dict(base, role="file", start=0, end=len(raw), removed=[], edits=[], text=None)
        if piece:
            return dict(base, role="restructure", start=unit["start"], end=unit["end"], removed=[], edits=[],
                        text=restructured(self.pieces[uid][piece - 1]))
        text = operations.unit_text(raw, unit)
        low, high, start, end = 0, len(text), unit["start"], unit["end"]
        if part:
            low, high = operations.part_bounds(raw, unit)[part - 1]
            start, end = unit["parts"][part - 1]["start"], unit["parts"][part - 1]["end"]
        edits = [(a - low, b - low, replacement, operation) for a, b, replacement, operation in
                 self.changes.get(uid, []) if low <= a and b <= high]
        offsets = self.offsets(path)
        removed = [line for line in self.removed.get(uid, []) if start <= offsets[line] < end]
        return dict(base, role="part" if part else "unit", start=start, end=end, removed=removed, edits=edits,
                    text=apply(text[low:high], edits))

    def header(self, segment):
        """A continued table's header and delimiter rows as its first part holds them after repairs, or None."""

        uid = segment["unit"]
        unit, raw = self.units[uid], self.raws[segment["source"]]
        last = self.sources[segment["source"]]["blocks"][unit["blocks"][-1]]
        if last["kind"] != "table":
            return None
        start, end = last["header"][0], last["delimiter"][1]
        low, high = operations.position(raw, unit, start), operations.position(raw, unit, end)
        edits = []
        for a, b, replacement, operation in self.changes.get(uid, []):
            require(b <= low or a >= high or (low <= a and b <= high), "header_edit",
                    f"an edit of {uid} crosses its table header")
            if low <= a and b <= high:
                edits.append((a - low, b - low, replacement, operation))
        return {"role": "header", "source": segment["source"], "ref": uid, "unit": uid, "start": start, "end": end,
                "edits": edits, "text": apply(operations.unit_text(raw, unit)[low:high], edits)}

    def definitions(self, path, held, value, moved):
        """The reference definitions an output's segments use and it does not hold, each rewritten for the output."""

        existing, copies, taken = _defined(value), [], {}
        for segment in held:
            source = self.sources[segment["source"]]
            labels = _labels(segment["final"])
            # The first definition of a label is the one a parser reads.
            first = {}
            for block in source["blocks"]:
                for item in block.get("definitions", []) if block["kind"] == "definitions" else []:
                    first.setdefault(item["id"], item)
            for label in sorted(labels & set(first)):
                item = first[label]
                if any(other["source"] == segment["source"] and other["role"] in ("unit", "part")
                       and other["start"] <= item["start"] < other["end"] for other in held):
                    continue
                owner = next((unit["id"] for unit in source["units"]
                              if unit["start"] <= item["start"] < unit["end"]), None)
                if owner is None or owner in self.retired:
                    continue
                text = lf(self.raws[segment["source"]][item["start"]:item["end"]]).decode("utf-8").rstrip("\n") + "\n"
                url = _defined(navigation.rewrite(text, segment["source"], path, moved)[0]).get(label)
                known = existing.get(label, taken.get(label))
                if known is not None:
                    require(known == url, "definition_conflict",
                            f"{path} would define {item['label']} twice with different destinations")
                    continue
                taken[label] = url
                copies.append({"role": "definition", "source": segment["source"], "ref": owner, "unit": owner,
                               "start": item["start"], "end": item["end"], "edits": [], "text": text})
        return copies

    def markdown(self, path, segments, moved):
        """A Markdown output's text and the records of its pieces in order."""

        value, records, previous = "", [], None

        def add(piece):
            nonlocal value
            final, rewrites = navigation.rewrite(piece["text"], piece["source"], path, moved)
            shift, before = 0, []
            for start, _end, old, new in rewrites:
                before.append([start - shift, start - shift + len(old), old, new])
                shift += len(new) - len(old)
            records.append({"role": piece["role"], "ref": piece["ref"], "source": piece["source"],
                            "start": piece["start"], "end": piece["end"],
                            "edits": [[a, b, r, list(o)] for a, b, r, o in piece["edits"]], "rewrites": before})
            piece["final"] = final
            value += final

        def gap():
            nonlocal value
            between = separator(value)
            if between:
                records.append({"role": "separator", "text": between})
                value += between

        for segment in segments:
            contiguous = previous is not None and previous["source"] == segment["source"] and "restructure" not in (
                previous["role"], segment["role"]) and previous["end"] == segment["start"]
            if not contiguous:
                gap()
                part = reference(segment["ref"])[1]
                header = self.header(segment) if part is not None and part > 1 else None
                if header is not None:
                    add(header)
            add(segment)
            previous = segment
        copies = self.definitions(path, segments, value, moved)
        if copies:
            gap()
            for copy in copies:
                add(copy)
        return finish(value), records

    def build(self):
        plans, everything = [], []
        for output in self.proposal["outputs"]:
            segments = [self.segment(output["path"], ref) for ref in output["units"]]
            plans.append((output, segments))
            everything += segments
        moved = navigation.relocation(self.raws, everything)
        files, records, homes = {}, [], {}
        for output, segments in plans:
            for segment in segments:
                homes.setdefault(segment["source"], set()).add(output["path"])
        for output, segments in plans:
            path = output["path"]
            if segments[0]["role"] == "file":
                files[path] = self.raws[segments[0]["source"]]
                records.append({"path": path, "role": "file", "ref": segments[0]["ref"],
                                "source": segments[0]["source"], "segments": [], "summary": None})
            else:
                text, pieces = self.markdown(path, segments, moved)
                files[path] = text.encode("utf-8")
                records.append({"path": path, "role": "markdown", "segments": pieces, "summary": output["summary"]})
            records[-1]["changes"] = self.classes(records[-1], files[path], homes)
        return files, records

    def classes(self, record, raw, homes):
        """The classes of change that made one output."""

        path, found = record["path"], set()
        if record["role"] == "file":
            sources, held = [record["source"]], []
        else:
            held = [piece for piece in record["segments"] if piece["role"] in PLACED]
            sources = list(dict.fromkeys(piece["source"] for piece in held))
        if len(sources) > 1:
            found.add("merge")
        if any(len(homes.get(source, ())) > 1 for source in sources):
            found.add("split")
        if sources and posixpath.dirname(path) != posixpath.dirname(sources[0]):
            found.add("move")
        if sources and posixpath.basename(path) != posixpath.basename(sources[0]):
            found.add("rename")
        for source in sources:
            keys = [reference(piece["ref"]) for piece in held if piece["source"] == source]
            order = [(int(uid[1:]), part or piece or 0) for uid, part, piece in keys]
            if order != sorted(order):
                found.add("order")
        for piece in record["segments"]:
            if piece["role"] == "restructure" or any(edit[3][0] == "repairs" for edit in piece.get("edits", [])):
                found.add("content")
            if piece["role"] in ("header", "definition") or piece.get("rewrites") or any(
                    edit[3][0] == "removals" for edit in piece.get("edits", [])):
                found.add("navigation")
        if not found and sources and raw != self.raws[sources[0]]:
            found.add("newline")
        return sorted(found)


def build(inventory, proposal):
    """The sealed candidate of a proposal with no findings, and every candidate file's bytes by path."""

    from . import review, skill_profile

    checked(inventory, "inventory")
    checked(proposal, "proposal")
    require(proposal["inventory_digest"] == inventory["digest"], "stale", "The proposal is of another inventory")
    render = _Render(inventory, proposal)
    files, records = render.build()
    for path, (kind, raw) in sorted(skill_profile.generate(inventory, proposal, records).items()):
        require(path not in files, "generated_collision", path)
        files[path] = raw
        records.append({"path": path, "role": "generated", "kind": kind, "segments": [], "summary": None,
                        "changes": ["generated"]})
    for record in records:
        raw = files[record["path"]]
        record.update(sha256=sha(raw), size=len(raw), lines=lines(raw))
    records.sort(key=lambda record: record["path"])
    file_map = {path: {unit["id"]: [] for unit in source["units"]} for path, source in render.sources.items()}
    for record in records:
        placed = [piece for piece in record["segments"] if piece["role"] in PLACED]
        if record["role"] == "file":
            placed = [record]
        for piece in placed:
            homes = file_map[piece["source"]][reference(piece["ref"])[0]]
            if record["path"] not in homes:
                homes.append(record["path"])
    candidate = seal("candidate", inventory_digest=inventory["digest"], proposal_digest=proposal["digest"],
                     outputs=records, file_map=file_map,
                     required_reviews=review.required(inventory, proposal, records))
    return candidate, files
