"""Fixes: what a reviewer gives with a rejection, checked against the candidate it reviewed and applied to the proposal.

A reviewer reads each item against its whole source pages, and a rejection names the fixes that make the item right,
so no other step has to guess what the reviewer meant. Each fix is data the engine checks and turns into a proposal
change, and a fix it cannot check is refused with the reason, which the reviewer reads in the next round:

- ``edit`` (``path`` items): ``before`` text the file holds exactly once and its ``after`` text, of ``type``
  ``content`` for prose, ``layout`` for whitespace in code or ``label`` for a fence's language. The engine finds the
  unit holding it and makes it a repair of that unit at its position, citing the fix. The text must lie in one unit
  and touch no link the engine rewrote and no line the engine removed. Inside a repair's text, an edit that gives
  back the source's text reverts the repair, whichever step made it; any other edit there replaces an earlier review
  fix and is refused in a repair of the source's defects. A content edit keeps to prose (``verify.content_kept``), a
  layout edit changes only whitespace and a label edit only a fence's language.
- ``path``, ``summary`` (``path`` and ``area`` items, and ``root``): a new kebab-case path for the file in a declared
  area, and a new "Open when" summary.
- ``top`` (``path`` items): the file's first line only repeats its path, so it leaves as a removal: a heading as a
  ``title``, or an "Open when", "Context:" or breadcrumb line of that kind.
- ``split`` (``path`` items): the file's units from ``target``, one of its references other than the first, move to
  a new file at ``path`` with its ``summary``.
- ``restore`` and ``retire`` (``path`` items): a retired unit the item hosts is placed in the file beside its
  neighbours from the same page, or a whole unit of the file is retired as content the skill does not need.
- ``place`` (``retirement`` items): the page's retired units go, in order, to a new file at ``path`` with its
  ``summary``.
- ``description`` and ``documentation_url`` (``profile`` and ``root`` items), ``topic`` (``area`` and ``root``) and
  ``folder`` (``area`` items, a new name beside it in the same parent folder): the values the skill profile renders.

An item's fixes apply in order, so a second ``top`` fix takes the line that stays after the first. ``check`` runs in
the review task on the candidate the reviewer read, after the item's earlier changes, and gives each kept fix the
change it makes; ``apply`` makes one item's changes on a proposal value, its folder changes after the others so every
change finds the paths the reviewer read, refusing a change that no longer applies.
"""

import bisect
import copy
import posixpath
import re
from typing import NoReturn

from . import assembly, clutter, naming, render, review
from . import proposal as operations
from .contracts import Failure, lf, require
from .inventory import PARSED, source_bytes
from .markdown import physical_lines
from .verify import FENCE, REVIEW_FIX, WHITESPACE, content_kept

KINDS = ("edit", "path", "summary", "top", "split", "restore", "retire", "place", "description", "documentation_url",
         "topic", "folder")
EDIT_TYPES = ("content", "layout", "label")
FIELDS = ("kind", "type", "target", "before", "after", "path", "summary", "text", "reason")
ALLOWED = {"path": ("edit", "path", "summary", "top", "split", "restore", "retire"),
           "area": ("summary", "topic", "folder"), "profile": ("description", "documentation_url"),
           "root": ("description", "documentation_url", "topic", "summary"), "retirement": ("place",)}
URL = re.compile(r"https?://\S+")
DESCRIPTION_LIMIT = 1024


def _refuse(reason) -> NoReturn:
    raise Failure("fix", reason)


class Facts:
    """The candidate one review round read: the proposal value, its rendered records and staged files."""

    def __init__(self, inventory, value, candidate, files):
        self.inventory, self.value, self.files = inventory, value, files
        self.records = {record["path"]: record for record in candidate["outputs"]}
        self.outputs = {item["path"]: index for index, item in enumerate(value["outputs"])}
        self.areas = {item["path"]: index for index, item in enumerate(value["areas"])}
        self.roots = {item["path"]: index for index, item in enumerate(value["profile"]["product_roots"])}
        self.sources = {source["path"]: source for source in inventory["sources"]}
        self.owner = {unit["id"]: source for source in inventory["sources"] for unit in source["units"]}
        self.units = {unit["id"]: unit for source in inventory["sources"] for unit in source["units"]}
        self.raws = {path: source_bytes(source) for path, source in self.sources.items()}
        self.hosted, self.gone = review.hosts(inventory, value), review.retired(inventory, value)
        self.pieces = {item["unit"]: list(item["parts"]) for item in value["repairs"] if item["kind"] == "restructure"}
        self.edits, _found = operations.unit_edits(inventory, value["retirements"], value["repairs"],
                                                   value["removals"])

    def text(self, path):
        return self.files[path].decode("utf-8")

    def layout(self, path):
        """Each placed piece of a Markdown output as (offset in the finished text, final text, segment)."""

        record, value, found = self.records[path], "", []
        for segment in record["segments"]:
            if segment["role"] == "separator":
                value += segment["text"]
                continue
            if segment["role"] == "restructure":
                uid, _part, number = render.reference(segment["ref"])
                base = render.restructured(self.pieces[uid][(number or 1) - 1])
            else:
                base = lf(self.raws[segment["source"]][segment["start"]:segment["end"]]).decode("utf-8")
            final = render.apply(base, segment["edits"])
            for start, end, _old, new in reversed(segment["rewrites"]):
                final = final[:start] + new + final[end:]
            found.append((len(value), final, segment))
            value += final
        lead = len(value) - len(render.LEADING.sub("", value))
        require(render.finish(value) == self.text(path), "fix", f"{path} is not the candidate the reviewer read")
        return [(offset - lead, final, segment) for offset, final, segment in found]

    def locate(self, path, before):
        """The unit holding ``before`` in an output, the position of ``before`` in the unit's text, and the earlier
        review fix repair it falls inside, if any."""

        text = self.text(path)
        count = text.count(before)
        if count != 1:
            _refuse(f"the before text occurs {count} times in {path}; give text it holds exactly once")
        position = text.index(before)
        for offset, final, segment in self.layout(path):
            if not offset <= position < offset + len(final):
                continue
            if position + len(before) > offset + len(final):
                _refuse("the before text spans two units of the file; edit each unit on its own")
            if segment["role"] not in ("unit", "part"):
                _refuse(f"the before text lies in a {segment['role']} the engine copies or split; it cannot change")
            inside = position - offset
            shift = 0
            for start, end, old, new in segment["rewrites"]:
                low = start + shift
                if inside < low + len(new) and low < inside + len(before):
                    _refuse("the before text touches a link destination the engine rewrote")
                if low + len(new) <= inside:
                    shift += len(new) - len(old)
            inside -= shift
            uid, part, _piece = render.reference(segment["ref"])
            raw, unit = self.raws[segment["source"]], self.units[uid]
            low, high = operations.part_bounds(raw, unit)[part - 1] if part else (0, len(
                operations.unit_text(raw, unit)))
            return self._through_edits(uid, low, high, inside, before)
        _refuse(f"the before text lies outside the units of {path}")
        return None

    def _through_edits(self, uid, low, high, inside, before):
        """``before`` at ``inside`` of a piece's edited text, the piece the unit's text from ``low`` to ``high``, as a
        position in the unit's text, with the repair whose after text holds it and the offset of ``before`` in that
        after text, or None and None."""

        shift = 0
        for start, end, after, (name, index) in self.edits.get(uid, []):
            if start < low or end > high:
                continue
            edited = start - low + shift
            if edited >= inside + len(before):
                break
            if edited + len(after) <= inside:
                shift += len(after) - (end - start)
                continue
            if edited <= inside and inside + len(before) <= edited + len(after) and name == "repairs":
                return uid, start, index, inside - edited
            _refuse("the before text touches text an engine removal or repair changed")
        at = low + inside - shift
        text = operations.unit_text(self.raws[self.owner[uid]["path"]], self.units[uid])
        if text[at:at + len(before)] != before:
            _refuse("the before text touches text an engine removal or repair changed")
        return uid, at, None, None


def _shape(fix):
    """Refuse a fix whose fields do not fit its kind."""

    require(isinstance(fix, dict) and set(fix) == set(FIELDS) and fix["kind"] in KINDS, "fix", "fix fields")
    if fix["kind"] == "edit":
        require(fix["type"] in EDIT_TYPES and isinstance(fix["before"], str) and fix["before"]
                and isinstance(fix["after"], str) and fix["after"] != fix["before"], "fix",
                "an edit gives its type and different before and after texts")


def _place(facts, path, own=None):
    """Refuse a new Markdown path that is not a safe kebab-case path in a declared area or that another output or
    router holds."""

    rel = operations._safe(path) if isinstance(path, str) else None
    if rel is None or rel != path or not path.endswith(".md"):
        _refuse(f"{path!r} is no safe relative Markdown path")
    if posixpath.dirname(path) not in facts.areas:
        _refuse(f"{posixpath.dirname(path)} is no declared area")
    taken = {item.casefold() for item in facts.outputs} | {item["router"].casefold() for item in facts.value["areas"]}
    if path.casefold() in taken and path != own:
        _refuse(f"{path} is another file's path")
    problems = naming.findings([(path, "markdown")])
    if problems:
        _refuse(f"{path}: {problems[0]['detail']}")


def _summary(value):
    if not (isinstance(value, str) and operations._summary(value)):
        _refuse(f"a summary is one line starting \"Open when \", within {operations.SUMMARY_LIMIT} characters")


def _line(value, limit):
    if not (isinstance(value, str) and operations._line(value, limit)):
        _refuse(f"the value is one line within {limit} characters")


def _kept(kind, text, at, before, after):
    """Refuse an edit of a unit's text that leaves its type: prose for content, whitespace for layout and a fence's
    language for label."""

    if kind == "content":
        reason = content_kept(text, at, before, after)
        if reason is not None:
            _refuse(f"a content edit keeps to prose, and {reason}")
    elif kind == "layout" and WHITESPACE.sub("", before) != WHITESPACE.sub("", after):
        _refuse("a layout edit changes only whitespace")
    elif kind == "label":
        old, new = before.split("\n"), after.split("\n")
        pairs = [(FENCE.match(a), FENCE.match(b)) for a, b in zip(old, new) if a != b]
        if len(old) != len(new) or not all(x and y and x.group(1) == y.group(1) for x, y in pairs):
            _refuse("a label edit changes only a fence's language")


def _edit(facts, path, fix):
    uid, at, replaced, offset = facts.locate(path, fix["before"])
    text = operations.unit_text(facts.raws[facts.owner[uid]["path"]], facts.units[uid])
    if replaced is not None:
        old = facts.value["repairs"][replaced]
        merged = old["after"][:offset] + fix["after"] + old["after"][offset + len(fix["before"]):]
        if merged == old["before"]:
            return {"op": "repair", "repair": None, "replaces": old}
        if not any(REVIEW_FIX.fullmatch(key) for key in old["evidence"]):
            _refuse("the before text lies in a repair of the source's defects; an edit there can only give back the "
                    "source's text, which reverts the repair")
        if old["kind"] != fix["type"]:
            _refuse("the before text lies in an earlier review fix of another type")
        _kept(old["kind"], text, old["at"], old["before"], merged)
        return {"op": "repair", "repair": dict(old, after=merged, reason=fix["reason"]), "replaces": old}
    _kept(fix["type"], text, at, fix["before"], fix["after"])
    repair = {"unit": uid, "kind": fix["type"], "before": fix["before"], "after": fix["after"], "parts": None,
              "reason": fix["reason"], "evidence": [], "at": at}
    return {"op": "repair", "repair": repair, "replaces": None}


def _top(facts, path, earlier):
    """The removal of an output's first line: the first line that stays in its leading units (``assembly.leading``)
    after the engine's edits and the item's ``earlier`` removals, when it is a heading or a one-line "Open when",
    "Context:" or breadcrumb paragraph that no edit touches."""

    output = facts.value["outputs"][facts.outputs[path]]
    parsed = {uid: source for uid, source in facts.owner.items() if source["role"] in PARSED}
    tops = assembly.leading(output["units"], parsed, set(facts.pieces))
    if not tops:
        _refuse("the file begins inside a unit the engine continued or split, whose lines stay")
    taken, _found = operations.unit_edits(facts.inventory, [], [], [change["removal"] for change in earlier
                                                                     if change["op"] == "removal"])
    for uid in tops:
        source, unit = facts.owner[uid], facts.units[uid]
        raw = facts.raws[source["path"]]
        offsets, contents = physical_lines(raw)
        edits = sorted([*facts.edits.get(uid, []), *taken.get(uid, [])])
        blocks = {block["line"]: block for block in source["blocks"]}
        first = bisect.bisect_right(offsets, unit["start"]) - 1
        for number in range(first, len(offsets)):
            if offsets[number] >= unit["end"]:
                break
            low = operations.position(raw, unit, offsets[number])
            high = low + len(contents[number])
            if not contents[number].strip() or clutter.anchors_only(contents[number]) or any(
                    start <= low and high <= end and not replacement for start, end, replacement, _op in edits):
                continue
            if any(start < high + 1 and low < end for start, end, _replacement, _op in edits):
                _refuse("the first line is one an engine edit already changes")
            block = blocks.get(number)
            if block is not None and block["kind"] == "heading":
                kind = "title"
            elif block is not None and block["kind"] == "paragraph":
                kind = clutter.top_kind(contents[number])
            else:
                kind = None
            if kind is None:
                _refuse("the first line is no heading, Open when, Context: or breadcrumb line")
            reason = operations.FIXED_REASONS["title"] if kind == "title" else clutter.REASONS[kind]
            return {"op": "removal", "removal": {"unit": uid, "line": contents[number].rstrip(" \t"), "kind": kind,
                                                 "reason": reason, "at": number}}
    _refuse("the file's leading units hold no line that stays")
    return None


def check(facts, item, fix, earlier=()):
    """The change one fix of a rejected item makes after the item's ``earlier`` changes, or a ``fix`` refusal with the
    reason."""

    _shape(fix)
    kind, path = fix["kind"], item["path"]
    if kind not in ALLOWED[item["kind"]]:
        _refuse(f"a {item['kind']} item takes {', '.join(ALLOWED[item['kind']])} fixes, not {kind}")
    if item["kind"] == "path":
        output = facts.value["outputs"][facts.outputs[path]]
        if kind == "edit":
            return _edit(facts, path, fix)
        if kind == "path":
            _place(facts, fix["path"])
            return {"op": "rename", "output": path, "path": fix["path"]}
        if kind == "summary":
            _summary(fix["summary"])
            return {"op": "summary", "output": path, "summary": fix["summary"]}
        if kind == "top":
            return _top(facts, path, earlier)
        if kind == "split":
            if fix["target"] not in output["units"][1:]:
                _refuse("a split starts at one of the file's references other than its first")
            _place(facts, fix["path"])
            _summary(fix["summary"])
            return {"op": "split", "output": path, "at": fix["target"], "path": fix["path"], "summary": fix["summary"]}
        if kind == "restore":
            if facts.hosted.get(fix["target"]) != item["id"]:
                _refuse(f"{fix['target']} is no retired unit this file hosts")
            return {"op": "restore", "output": path, "unit": fix["target"]}
        whole = [ref for ref in output["units"] if render.reference(ref)[1:] == (None, None)]
        if fix["target"] not in whole or len(output["units"]) < 2:
            _refuse("a retirement takes a whole unit of the file, and the file keeps another")
        _line(fix["reason"], operations.REASON_LIMIT)
        return {"op": "retire", "output": path, "unit": fix["target"], "reason": fix["reason"]}
    if item["kind"] == "retirement":
        _place(facts, fix["path"])
        _summary(fix["summary"])
        return {"op": "place", "page": path, "path": fix["path"], "summary": fix["summary"]}
    if item["kind"] == "area":
        if kind == "folder":
            new = fix["path"]
            if not isinstance(new, str) or posixpath.dirname(new) != posixpath.dirname(path) or new in facts.areas:
                _refuse("a folder fix gives a new name beside the area, in the same parent folder")
            problems = naming.findings([(f"{new}/INDEX.md", "router")])
            if problems or not naming.kebab(posixpath.basename(new)):
                _refuse(f"{new} is no kebab-case folder name")
            return {"op": "folder", "area": path, "to": new}
        if kind == "topic":
            _line(fix["text"], operations.TOPIC_LIMIT)
            return {"op": "area", "area": path, "field": "topic", "value": fix["text"]}
        _summary(fix["summary"])
        return {"op": "area", "area": path, "field": "summary", "value": fix["summary"]}
    root = item["id"].split(":", 1)[1] if item["kind"] == "root" else None
    if kind in ("description", "documentation_url", "topic"):
        value = fix["text"]
        if kind == "description":
            _line(value, DESCRIPTION_LIMIT - 1)
        elif kind == "topic":
            _line(value, operations.TOPIC_LIMIT)
        elif not (isinstance(value, str) and URL.fullmatch(value)):
            _refuse("a documentation URL is one http or https URL")
    else:
        value = fix["summary"]
        _summary(value)
    return {"op": "root" if root else "profile", "root": root, "field": kind, "value": value}


def _insert(units, unit, ids):
    """Where a restored unit goes among an output's references: after the last one of its page placed before it,
    else before the first one of its page placed after it, else at the end."""

    number = int(unit[1:])
    same = [index for index, ref in enumerate(units) if render.reference(ref)[0] in ids]
    before = [index for index in same if int(render.reference(units[index])[0][1:]) < number]
    after = [index for index in same if int(render.reference(units[index])[0][1:]) > number]
    position = before[-1] + 1 if before else after[0] if after else len(units)
    return units[:position] + [unit] + units[position:]


def apply(inventory, value, changes, restorable):
    """A proposal value with one item's changes made in order, its folder changes last, deepest area first, since
    each change names the paths the reviewer read; a ``fix`` refusal when one no longer applies.

    ``restorable`` holds, by unit ID, the engine's removals and the kept repairs a retired unit would have, which a
    unit placed again takes back."""

    value = copy.deepcopy(value)
    changes = [*[change for change in changes if change["op"] != "folder"],
               *sorted((change for change in changes if change["op"] == "folder"),
                       key=lambda change: -change["area"].count("/"))]

    def back(uid):
        value["removals"] += copy.deepcopy(restorable.get(uid, {}).get("removals", []))
        value["repairs"] += copy.deepcopy(restorable.get(uid, {}).get("repairs", []))

    paths = {item["path"]: item for item in value["outputs"]}
    by_path = {source["path"]: source for source in inventory["sources"]}
    owner = {unit["id"]: source for source in inventory["sources"] for unit in source["units"]}
    for change in changes:
        op = change["op"]
        if op == "repair":
            if change["replaces"] is not None:
                if change["replaces"] not in value["repairs"]:
                    _refuse("the repair it replaces is gone")
                position = value["repairs"].index(change["replaces"])
                if change["repair"] is None:
                    del value["repairs"][position]
                else:
                    value["repairs"][position] = change["repair"]
            else:
                value["repairs"].append(change["repair"])
        elif op == "removal":
            value["removals"].append(change["removal"])
        elif op in ("rename", "summary", "split", "restore", "retire"):
            output = paths.get(change["output"])
            if output is None:
                _refuse(f"{change['output']} is gone")
            if op == "rename":
                output["path"] = change["path"]
            elif op == "summary":
                output["summary"] = change["summary"]
            elif op == "split":
                if change["at"] not in output["units"][1:]:
                    _refuse("the split point is gone")
                cut = output["units"].index(change["at"])
                value["outputs"].insert(value["outputs"].index(output) + 1, {
                    "path": change["path"], "units": output["units"][cut:], "summary": change["summary"]})
                output["units"] = output["units"][:cut]
            elif op == "restore":
                kept = [item for item in value["retirements"] if item["target"] != change["unit"]]
                if len(kept) == len(value["retirements"]):
                    _refuse(f"{change['unit']} is no longer retired by itself")
                value["retirements"] = kept
                ids = {unit["id"] for unit in owner[change["unit"]]["units"]}
                output["units"] = _insert(output["units"], change["unit"], ids)
                back(change["unit"])
            else:
                if change["unit"] not in output["units"]:
                    _refuse(f"{change['unit']} is no longer in the file")
                output["units"].remove(change["unit"])
                value["retirements"].append({"target": change["unit"], "kind": "content", "reason": change["reason"]})
                value["removals"] = [item for item in value["removals"] if item["unit"] != change["unit"]]
                value["repairs"] = [item for item in value["repairs"] if item["unit"] != change["unit"]]
        elif op == "place":
            source = by_path[change["page"]]
            ids = [unit["id"] for unit in source["units"]]
            fixed = operations.fixed(inventory)["retirements"]
            taken, kept = [], []
            for item in value["retirements"]:
                if item not in fixed and (item["target"] == change["page"] or item["target"] in ids):
                    taken += ids if item["target"] == change["page"] else [item["target"]]
                else:
                    kept.append(item)
            if not taken:
                _refuse(f"{change['page']} holds no retired unit to place")
            value["retirements"] = kept
            placed = sorted(set(taken), key=ids.index)
            value["outputs"].append({"path": change["path"], "units": placed, "summary": change["summary"]})
            for uid in placed:
                back(uid)
        elif op == "area":
            area = next((item for item in value["areas"] if item["path"] == change["area"]), None)
            if area is None:
                _refuse(f"{change['area']} is gone")
            area[change["field"]] = change["value"]
        elif op == "folder":
            old, new = change["area"], change["to"]
            if not any(item["path"] == old for item in value["areas"]):
                _refuse(f"{old} is gone")

            def moved(path):
                return new + path[len(old):] if path == old or path.startswith(old + "/") else path

            for item in value["areas"]:
                item["path"], item["router"] = moved(item["path"]), moved(item["router"])
            for item in value["outputs"]:
                item["path"] = moved(item["path"])
        elif op == "profile":
            value["profile"][change["field"]] = change["value"]
        else:
            root = next((item for item in value["profile"]["product_roots"] if item["path"] == change["root"]), None)
            if root is None:
                _refuse(f"the product root {change['root']} is gone")
            root[change["field"]] = change["value"]
    return value
