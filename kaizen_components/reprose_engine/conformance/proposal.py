"""Proposal: the operations of one conformance round, checked against the inventory before anything renders.

A model proposes and code verifies. A round's operations, assembled from its model answers with the fixed operations
each file's role decides, are checked here for everything rendering needs: every reference names a unit that exists,
every unit is placed exactly once or retired, paths are safe and distinct, Markdown lands in a declared area, and
every repair and top-line removal addresses text its unit holds exactly once. The model contract checks each answer's
shape on receipt, so a shape problem here is a contract refusal. Every other problem is a structural finding naming
the operations behind it, for a correction round of the batches that proposed them, and a proposal with findings
never renders. Nothing here limits a filename's form or keeps an output beside its source: naming is a verify check,
and links follow a moved file.

Operations:

- ``outputs``: a path and the ordered references it holds, from one source or several: units (``u12``), the parts of
  an oversized unit (``u12.3``) or the parts a restructure repair declares (``u12-r1``). Keeping a file is an output
  of all its units at its own path. A Markdown output sits in a skill root's ``references`` tree, either directly
  inside a declared area, with an "Open when" summary for its router and catalog, or in a translation folder
  (``references/<tag>/``) mirroring an English output's path. A whole-file unit stands alone and keeps its extension,
  and front matter stands first in its output.
- ``areas``: subject folders, each with a topic, an "Open when" summary and a router file directly inside it. An area
  below a top-level area has its parent declared, so every area is reachable from its skill root's ``SKILL.md``, and
  every area holds an output or another area.
- ``repairs``: a ``layout``, ``label`` or ``content`` repair replaces its ``before`` text with its ``after`` text,
  where ``at``, a position in its unit's text, names it, or else where its unit holds it exactly once. A
  ``restructure``, which only the engine makes (``splitting``), replaces its whole unit with ``parts``: the unit's text
  after its other edits, split, so those edits fold into it. Content and restructure repairs cite evidence: an
  imported or captured item, an engine finding about the same unit, or a review fix. Whether a repair keeps to its
  kind is a verify check.
- ``retirements``: a source file or a unit leaves the candidate as regenerated navigation, a retrieval artifact or
  retired content. Review sees every one but the fixed ones.
- ``removals``: lines the engine removes, each naming its unit, its 0-based source line (``at``) and that line's
  text, and taking the blank lines after it: an anchor label below a heading (``anchor``), a heading repeating the one
  above it (``duplicate_heading``), a code block's copy flattened onto the line after it (``code_copy``), a
  publication marker line an earlier staging step left (``marker``) and an "Open
  when", "Context:" or breadcrumb line at a source's top (``open_when``, ``context``, ``breadcrumb``), each by the
  clutter rules wherever it stands; and a ``title``, a heading an output begins with when it only repeats the path,
  which must stand at the top of its source or of the unit the output places first, below nothing that stays, so a
  run of such headings at the top may each leave. A model declares no removal: a decompose answer names the outputs
  whose title leaves, and review names a file's first line that only repeats its path.
- ``profile``: the values the skill profile renders, with the separate product roots and the translation tags it
  declares. Their content is the skill profile's check.

Repairs and removals address a unit's text as an output holds it: UTF-8 with no byte order mark and LF line endings.
Edits of one unit never overlap, and none crosses a part boundary of a unit placed in parts.
"""

import bisect
import posixpath
import re

from . import clutter
from . import skill_profile
from .clutter import anchors_only
from .contracts import Failure, checked, fields, lf, require, seal
from .inventory import PARSED, VERSION_CONTROL, catalog_file, product_roots, source_bytes
from .markdown import physical_lines
from .paths import relative

OPERATIONS = {
    "outputs": ("path", "units", "summary"),
    "areas": ("path", "topic", "summary", "router"),
    "repairs": ("unit", "kind", "before", "after", "parts", "reason", "evidence", "at"),
    "retirements": ("target", "kind", "reason"),
    "removals": ("unit", "line", "kind", "reason", "at"),
}
PROFILE = ("description", "metadata", "last_updated", "documentation_url", "translations", "product_roots")
TRANSLATION = ("tag", "name")
PRODUCT_ROOT = ("path", "topic", "summary", "description", "metadata", "documentation_url")
REPAIR_KINDS = ("layout", "label", "content", "restructure")
# The repair kinds a model declares; only the engine restructures.
MODEL_REPAIR_KINDS = ("layout", "label", "content")
RETIREMENT_KINDS = ("navigation", "artifact", "content")
# Every removal is the engine's: a title at the top of an output, and the clutter kinds wherever they stand.
MARKER = "marker"
TOP_KINDS = ("open_when", "breadcrumb", "context")
REMOVAL_KINDS = ("title", *TOP_KINDS, "anchor", "duplicate_heading", "code_copy", MARKER)
REFERENCE = re.compile(r"(u[1-9][0-9]*)(?:\.([1-9][0-9]*)|-r([1-9][0-9]*))?")
TAG = re.compile(r"[a-z]{2,3}(?:-[a-z0-9]{2,8})*")
TOPIC_LIMIT, SUMMARY_LIMIT, REASON_LIMIT = 120, 300, 1000
FIXED_REASONS = {
    "catalog": "The skill profile regenerates topic catalogs from the areas and outputs.",
    "selector": "The skill profile regenerates the language selector from the declared translations.",
    "front_matter": "The skill profile regenerates front matter from the profile values.",
    MARKER: "An earlier staging step wrote this line; the file's path carries the context it gives.",
    "title": "The path is the file's title, and this heading only repeats it.",
}


def _strings(value):
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


def _mapping(value):
    return isinstance(value, dict) and all(isinstance(item, str) for item in value.values())


def _texts(item, keys, nullable=()):
    return all(isinstance(item[key], str) or (key in nullable and item[key] is None) for key in keys)


def _position(value):
    return type(value) is int and value >= 0


def _shape(value):
    """The proposal's contract: every field present with its type, and every kind one of its kind's values."""

    fields(value, ("round", *OPERATIONS, "profile"))
    require(type(value["round"]) is int and value["round"] >= 1, "contract", "round must be a positive integer")
    for name, keys in OPERATIONS.items():
        require(isinstance(value[name], list), "contract", f"{name} must be a list")
        for item in value[name]:
            fields(item, keys)
    require(all(_texts(item, ("path", "summary"), ("summary",)) and _strings(item["units"])
                for item in value["outputs"]), "contract", "output fields")
    require(all(_texts(item, OPERATIONS["areas"]) for item in value["areas"]), "contract", "area fields")
    require(all(_texts(item, ("unit", "before", "after", "reason"), ("before", "after"))
                and item["kind"] in REPAIR_KINDS and (item["parts"] is None or _strings(item["parts"]))
                and _strings(item["evidence"]) and (item["at"] is None or _position(item["at"]))
                for item in value["repairs"]), "contract", "repair fields")
    require(all(_texts(item, ("target", "reason")) and item["kind"] in RETIREMENT_KINDS
                for item in value["retirements"]), "contract", "retirement fields")
    require(all(_texts(item, ("unit", "line", "reason")) and item["kind"] in REMOVAL_KINDS and _position(item["at"])
                for item in value["removals"]), "contract", "removal fields")
    profile = value["profile"]
    fields(profile, PROFILE)
    require(_texts(profile, ("description", "last_updated", "documentation_url"), ("documentation_url",))
            and _mapping(profile["metadata"]) and isinstance(profile["translations"], list)
            and isinstance(profile["product_roots"], list), "contract", "profile fields")
    for item in profile["translations"]:
        fields(item, TRANSLATION)
        require(_texts(item, TRANSLATION), "contract", "translation fields")
    for item in profile["product_roots"]:
        fields(item, PRODUCT_ROOT)
        require(_texts(item, ("path", "topic", "summary", "description", "documentation_url"), ("documentation_url",))
                and _mapping(item["metadata"]), "contract", "product root fields")


def _safe(path):
    """A path ``paths.relative`` accepts with no version-control folder in it, or None."""

    try:
        rel = relative(path)
    except Failure:
        return None
    return None if set(rel.split("/")) & set(VERSION_CONTROL) else rel


def _line(text, limit):
    """A one-line text holding more than space, within its limit."""

    return bool(text.strip()) and len(text) <= limit and text.splitlines() == [text]


def _summary(text):
    return _line(text, SUMMARY_LIMIT) and skill_profile.is_summary(text)


def _occurrences(text, part):
    """Where a text holds a part, overlapping occurrences included, up to two."""

    found, at = [], text.find(part)
    while at >= 0 and len(found) < 2:
        found.append(at)
        at = text.find(part, at + 1)
    return found


def generated(roots):
    """The paths the skill profile renders for each skill root: its entrypoint, language selector and catalog. It also
    renders a language selector, named as the root's is, in each area holding a focused catalog, so no output or
    router takes that name."""

    return [f"{root}/{name}" if root else name for root in roots for name in skill_profile.generated()]


def unit_text(raw, unit):
    """A unit's text as an output holds it."""

    return lf(raw[unit["start"]:unit["end"]]).decode("utf-8")


def position(raw, unit, offset):
    """A byte offset of a unit's file as a position in the unit's text."""

    return len(lf(raw[unit["start"]:offset]).decode("utf-8"))


def part_bounds(raw, unit):
    """Each part's range in its unit's text."""

    return [(position(raw, unit, part["start"]), position(raw, unit, part["end"])) for part in unit["parts"]]


class _Check:
    """One proposal checked against one inventory, collecting its findings."""

    def __init__(self, inventory, value, evidence):
        self.value, self.evidence, self.found = value, evidence, []
        self.sources = {source["path"]: source for source in inventory["sources"]}
        self.unit = {unit["id"]: unit for source in inventory["sources"] for unit in source["units"]}
        self.owner = {unit["id"]: source["path"] for source in inventory["sources"] for unit in source["units"]}
        self.detected = product_roots(self.sources)
        self.roots, self.tags, self.retired, self.restructured = [""], set(), {}, {}
        self.edits, self.placed, self.paths, self.routers, self.areas, self.tops = {}, {}, {}, {}, {}, {}
        self.markdown, self.english, self.generated, self.refused, self._cache = [], set(), set(), set(), {}
        self.removed, self._copies = {}, {}

    def finding(self, code, path, detail, *operations):
        self.found.append({"code": code, "path": path, "detail": detail,
                           "operations": [[name, index] for name, index in operations]})

    def raw(self, path):
        if path not in self._cache:
            raw = source_bytes(self.sources[path])
            self._cache[path] = raw, physical_lines(raw), [block["start"] for block in self.sources[path]["blocks"]]
        return self._cache[path]

    def copies(self, path):
        """The physical lines of a source that copy the fenced code block above them."""

        if path not in self._copies:
            self._copies[path] = clutter.code_copies(self.raw(path)[1][1])
        return self._copies[path]

    def reason(self, item, path, operation):
        if not item["reason"].strip() or len(item["reason"]) > REASON_LIMIT:
            self.finding("reason", path, f"a reason is required, within {REASON_LIMIT} characters", operation)

    def tree(self, path):
        """The ``references/`` prefix of the skill root whose reference tree holds a path, or None."""

        for root in self.roots:
            prefix = f"{root}/references/" if root else "references/"
            if path.startswith(prefix):
                return prefix
        return None

    def reserved(self, path):
        # The main root's product selector, which the profile renders for a skill with product roots, is reserved too.
        name, value = posixpath.basename(path).casefold(), skill_profile.data()
        return (path.casefold() in self.generated or path.casefold() == value["products"]["path"].casefold()
                or name in (value["templates"]["placeholder"].casefold(), skill_profile.selector_name().casefold())
                or catalog_file(name))

    def profile(self):
        profile, declared = self.value["profile"], set()
        for index, root in enumerate(profile["product_roots"]):
            operation, path = ("product_roots", index), root["path"]
            if (_safe(path) != path or "/" in path or path in ("references", *skill_profile.template_folders())
                    or path in declared):
                self.finding("product_root", path, "a product root is one distinct top-level folder, never references "
                             "or a template folder", operation)
                continue
            declared.add(path)
            self.roots.append(path)
            if not _line(root["topic"], TOPIC_LIMIT) or not _summary(root["summary"]):
                self.finding("product_root", path, f"a product root has a one-line topic within {TOPIC_LIMIT} "
                             f"characters and an \"Open when\" summary within {SUMMARY_LIMIT}", operation)
        self.generated = {path.casefold() for path in generated(self.roots)}
        for path in self.detected:
            if path not in declared:
                self.finding("product_root_missing", f"{path}/SKILL.md", f"{path} holds its own SKILL.md, so the "
                             "profile declares it as a product root")
        for index, translation in enumerate(profile["translations"]):
            tag = translation["tag"]
            if not TAG.fullmatch(tag) or tag in self.tags or not _line(translation["name"], TOPIC_LIMIT):
                self.finding("translation", tag, "a translation is a distinct lowercase language tag with a one-line "
                             "name", ("translations", index))
            self.tags.add(tag)

    def retirements(self):
        for index, item in enumerate(self.value["retirements"]):
            operation, target = ("retirements", index), item["target"]
            if target in self.sources:
                path, ids = target, [unit["id"] for unit in self.sources[target]["units"]]
            elif target in self.unit:
                path, ids = self.owner[target], [target]
            else:
                self.finding("retirement_target", target, "names no source file or unit", operation)
                continue
            self.reason(item, path, operation)
            for uid in ids:
                if uid in self.retired:
                    self.finding("retirement_repeated", path, f"{uid} is retired twice", self.retired[uid], operation)
                self.retired.setdefault(uid, operation)

    def cite(self, item, uid, path, operation):
        if self.evidence is None:
            return
        if item["kind"] in ("content", "restructure") and not item["evidence"]:
            self.finding("repair_evidence", path, f"a {item['kind']} repair of {uid} cites evidence", operation)
        for key in item["evidence"]:
            if key not in self.evidence:
                self.finding("repair_evidence", path, f"evidence {key} does not exist", operation)
            elif self.evidence[key] not in (None, uid):
                self.finding("repair_evidence", path, f"finding {key} is about {self.evidence[key]}, not {uid}",
                             operation)

    def repairs(self):
        for index, item in enumerate(self.value["repairs"]):
            operation, uid = ("repairs", index), item["unit"]
            if uid not in self.unit or self.unit[uid]["kind"] == "file":
                self.finding("repair_unit", uid, "a repair names a unit of a Markdown file", operation)
                continue
            path = self.owner[uid]
            self.reason(item, path, operation)
            self.cite(item, uid, path, operation)
            if uid in self.retired:
                self.finding("repair_retired", path, f"{uid} is retired", self.retired[uid], operation)
            if item["kind"] == "restructure":
                parts = item["parts"]
                if (item["before"] is not None or item["after"] is not None or item["at"] is not None or not parts
                        or len(parts) < 2 or not all(part.strip() for part in parts)):
                    self.finding("repair_parts", path, f"a restructure of {uid} replaces the whole unit with two or "
                                 "more parts", operation)
                elif uid in self.restructured:
                    self.finding("repair_restructure", path, f"{uid} is restructured twice", self.restructured[uid][1],
                                 operation)
                else:
                    self.restructured[uid] = len(parts), operation
                continue
            before, after = item["before"], item["after"]
            if item["parts"] is not None or not before or after is None or after == before:
                self.finding("repair_text", path, f"a {item['kind']} repair of {uid} replaces before text with "
                             "different after text", operation)
                continue
            raw, _lines, _starts = self.raw(path)
            text = unit_text(raw, self.unit[uid])
            if item["at"] is not None:
                if text[item["at"]:item["at"] + len(before)] != before:
                    self.finding("repair_before", path, f"{uid} does not hold the before text at {item['at']}",
                                 operation)
                    continue
                found = [item["at"]]
            else:
                found = _occurrences(text, before)
            if len(found) != 1:
                count = "more than once" if found else "nowhere"
                self.finding("repair_before", path, f"{uid} holds the before text {count}", operation)
                continue
            self.edits.setdefault(uid, []).append((found[0], found[0] + len(before), after, operation))

    def covered(self, path, line, kind):
        """The lines a removal of one kind takes from its line on, or None when the line is not of that kind."""

        raw, (offsets, contents), starts = self.raw(path)
        blocks = self.sources[path]["blocks"]
        index = bisect.bisect_right(starts, offsets[line]) - 1
        block = blocks[index]
        text = contents[line].strip()
        if block["line"] != line:
            return None

        def construct():
            end = line
            while end < len(offsets) and offsets[end] < block["end"] and contents[end].strip():
                end += 1
            return range(line, end)

        if kind == "title":
            return construct() if block["kind"] == "heading" else None
        if kind == "duplicate_heading":
            return construct() if clutter.duplicate(blocks, contents, index) else None
        if kind == "code_copy":
            if not clutter.code_copy(blocks, self.copies(path), index):
                return None
            return construct() if block["kind"] == "heading" else range(line, line + 1)
        if kind == "anchor":
            if not clutter.anchor_line(blocks, contents, index):
                return None
            return construct() if block["kind"] == "heading" else range(line, line + 1)
        if kind == MARKER:
            # The marker is a quote of that one line.
            quoted = raw[block["start"]:block["end"]].strip()
            if block["kind"] == "blockquote" and b"\n" not in quoted and clutter.staging_marker(text):
                return range(line, line + 1)
            return None
        if block["kind"] == "paragraph" and len(construct()) == 1 and clutter.top_kind(text) == kind:
            return range(line, line + 1)
        return None

    def removals(self):
        # A file with a removal that names no line of its kind is left out of the top check, since that removal's own
        # finding is the cause of any line above the others staying.
        claims, held, failed = [], {}, set()
        for index, item in enumerate(self.value["removals"]):
            operation, uid = ("removals", index), item["unit"]
            if (uid not in self.unit or self.sources[self.owner[uid]]["role"] not in PARSED
                    or self.unit[uid]["kind"] == "front_matter"):
                self.finding("removal_unit", uid, "a removal names a unit of a Markdown file", operation)
                continue
            path, unit = self.owner[uid], self.unit[uid]
            self.reason(item, path, operation)
            if uid in self.retired:
                self.finding("removal_retired", path, f"{uid} is retired", self.retired[uid], operation)
            raw, (offsets, contents), _starts = self.raw(path)
            at = item["at"]
            if not (at < len(offsets) and unit["start"] <= offsets[at] < unit["end"]
                    and contents[at].rstrip(" \t") == item["line"].rstrip(" \t")):
                self.finding("removal_line", path, f"{uid} does not hold the line at line {at + 1}", operation)
                failed.add(path)
                continue
            lines = self.covered(path, at, item["kind"])
            if lines is None:
                self.finding("removal_kind", path, f"line {at + 1} is no {item['kind'].replace('_', ' ')} line",
                             operation)
                failed.add(path)
                continue
            claims.append((path, uid, lines, item["kind"], operation))
            held.setdefault(path, set()).update(lines)
        # The top of a reference file is its source's top, or the top of the unit an output places first, such as one
        # page of a source joining several, each under its own title.
        firsts = {}
        for item in self.value["outputs"]:
            if item["units"]:
                firsts.setdefault(item["units"][0], item["path"])
        for path, uid, lines, kind, operation in claims:
            raw, (offsets, contents), _starts = self.raw(path)
            top = bisect.bisect_right(offsets, self.unit[uid]["start"]) - 1 if uid in firsts else 0
            kept = [number for number in range(top, lines[0]) if number not in held[path] and contents[number].strip()
                    and not anchors_only(contents[number])]
            # Only a title must stand at the top; the clutter kinds leave wherever their rules find them.
            if kept and path not in failed and kind == "title":
                self.finding("removal_top", path, f"line {lines[0] + 1} is below line {kept[0] + 1}, which stays",
                             operation)
            unit, end = self.unit[uid], lines[-1] + 1
            while end < len(offsets) and offsets[end] < unit["end"] and not contents[end].strip():
                end += 1
            self.removed.setdefault(uid, set()).update(range(lines[0], end))
            stop = offsets[end] if end < len(offsets) else len(raw)
            self.edits.setdefault(uid, []).append((position(raw, unit, offsets[lines[0]]),
                                                   position(raw, unit, min(stop, unit["end"])), "", operation))

    def resolve(self, ref):
        """The unit a reference names, or None."""

        match = REFERENCE.fullmatch(ref)
        if match is None or match.group(1) not in self.unit:
            return None
        uid, part, piece = match.groups()
        if part is not None and int(part) > len(self.unit[uid]["parts"]):
            return None
        if piece is not None and int(piece) > self.restructured.get(uid, (0, None))[0]:
            return None
        return uid

    def outputs(self):
        for index, item in enumerate(self.value["outputs"]):
            operation, path = ("outputs", index), _safe(item["path"])
            if path is None:
                self.finding("output_path", item["path"], "an output path is a safe relative path outside version "
                             "control", operation)
                continue
            if path in self.paths:
                self.finding("output_repeated", path, "two outputs share a path", self.paths[path], operation)
                continue
            self.paths[path] = operation
            refs = item["units"]
            placeholder = skill_profile.data()["templates"]["placeholder"]
            kept = posixpath.basename(path) == placeholder and path in self.sources and refs == [
                unit["id"] for unit in self.sources[path]["units"]]
            if self.reserved(path) and not kept:
                self.finding("output_reserved", path, "the skill profile generates this path", operation)
                self.refused.add(path)
            if not refs:
                self.finding("output_empty", path, "an output holds at least one unit", operation)
                continue
            owners = []
            for ref in refs:
                uid = self.resolve(ref)
                if uid is None:
                    self.finding("unit_unknown", path, f"{ref} names no unit, part or restructure part", operation)
                    continue
                self.placed.setdefault(ref, []).append(operation)
                owners.append(uid)
            files = [uid for uid in owners if self.unit[uid]["kind"] == "file"]
            if files:
                extension = posixpath.splitext(self.owner[files[0]])[1].casefold()
                if len(refs) > 1:
                    self.finding("output_mixed", path, "a whole-file unit stands alone in its output", operation)
                    continue
                if posixpath.splitext(path)[1].casefold() != extension:
                    self.finding("output_extension", path, f"{files[0]} keeps the extension of "
                                 f"{self.owner[files[0]]}", operation)
                if item["summary"] is not None:
                    self.finding("output_summary", path, "only a Markdown output in an area has a summary", operation)
            elif owners:
                if any(self.unit[uid]["kind"] == "front_matter" for uid in owners[1:]):
                    self.finding("front_matter_place", path, "front matter stands first in its output", operation)
                if path.endswith(".md"):
                    self.markdown.append((path, item, operation))
                else:
                    self.finding("output_markdown", path, "Markdown units go to a .md output", operation)

    def declared_areas(self):
        for index, item in enumerate(self.value["areas"]):
            operation, path = ("areas", index), _safe(item["path"])
            prefix = None if path is None else self.tree(path + "/")
            if path is None or prefix is None:
                self.finding("area_path", item["path"], "an area is a folder of a skill root's references tree",
                             operation)
                continue
            if path[len(prefix):].split("/")[0] in self.tags:
                self.finding("area_translation", path, "a translation folder mirrors the English areas and is no area",
                             operation)
                continue
            if path in self.areas:
                self.finding("area_repeated", path, "two areas share a folder", self.areas[path], operation)
                continue
            self.areas[path], self.tops[path] = operation, prefix[:-1]
            if not _line(item["topic"], TOPIC_LIMIT):
                self.finding("area_topic", path, f"an area has a one-line topic within {TOPIC_LIMIT} characters",
                             operation)
            if not _summary(item["summary"]):
                self.finding("area_summary", path, f"an area has a one-line \"Open when\" summary within "
                             f"{SUMMARY_LIMIT} characters", operation)
            router = _safe(item["router"])
            if router is None or posixpath.dirname(router) != path or not router.endswith(".md") or self.reserved(
                    router):
                self.finding("area_router", path, f"the router {str(item['router'])[:200]} is not a Markdown file "
                             "directly inside its area at a path the skill profile leaves free: a router is named by "
                             f"its path from the skill root, such as {path}/INDEX.md", operation)
            elif router in self.paths:
                self.finding("area_router", path, f"{router} is an output too", self.paths[router], operation)
            else:
                self.routers[router] = operation

    def placement(self):
        translations = []
        for path, item, operation in self.markdown:
            prefix = self.tree(path)
            if prefix is None:
                self.finding("output_place", path, "a Markdown output sits in a skill root's references tree",
                             operation)
                continue
            head, _, rest = path[len(prefix):].partition("/")
            if rest and head in self.tags:
                translations.append((path, prefix + rest, item, operation))
                continue
            self.english.add(path)
            if posixpath.dirname(path) not in self.areas:
                self.finding("output_area", path, f"{posixpath.dirname(path)} is no declared area", operation)
            if item["summary"] is None or not _summary(item["summary"]):
                self.finding("output_summary", path, f"an output in an area has a one-line \"Open when\" summary "
                             f"within {SUMMARY_LIMIT} characters", operation)
        for path, counterpart, item, operation in translations:
            if counterpart not in self.english:
                self.finding("output_translation", path, f"a translation mirrors an English output at {counterpart}",
                             operation)
            if item["summary"] is not None:
                self.finding("output_summary", path, "a translation takes its English output's summary", operation)
        holding = {posixpath.dirname(path) for path in [*self.english, *self.areas]}
        for path, operation in self.areas.items():
            top, parent = self.tops[path], posixpath.dirname(path)
            if path != top and parent != top and parent not in self.areas:
                self.finding("area_parent", path, f"its parent {parent} is no declared area", operation)
            if path not in holding:
                self.finding("area_empty", path, "an area holds an output or another area", operation)

    def coverage(self):
        for uid, unit in self.unit.items():
            path, count = self.owner[uid], self.restructured.get(uid, (0, None))[0]
            parts = [f"{uid}.{number}" for number in range(1, len(unit["parts"]) + 1)]
            pieces = [f"{uid}-r{number}" for number in range(1, count + 1)]
            refs = [ref for ref in (uid, *parts, *pieces) if ref in self.placed]
            if uid in self.retired:
                for ref in refs:
                    self.finding("unit_retired", path, f"{ref} is placed, and {uid} is retired", self.retired[uid],
                                 *self.placed[ref])
                continue
            expected = pieces if count else parts if any(ref in self.placed for ref in parts) else [uid]
            for ref in refs:
                if ref not in expected:
                    detail = f"{uid} is restructured, so its restructure parts are placed instead" if count else (
                        f"{uid} is placed whole and in parts")
                    self.finding("unit_split", path, detail, *self.placed[ref])
            for ref in expected:
                held = self.placed.get(ref, [])
                if not held:
                    self.finding("unit_unplaced", path, f"{ref} is neither placed nor retired")
                elif len(held) > 1:
                    self.finding("unit_repeated", path, f"{ref} is placed {len(held)} times", *held)

    def overlaps(self):
        # A restructure folds its unit's other edits: its parts are the unit's text after them, split.
        for uid in sorted(set(self.edits) | set(self.restructured)):
            path, edits = self.owner[uid], sorted(self.edits.get(uid, []))
            for first, second in zip(edits, edits[1:]):
                if second[0] < first[1]:
                    self.finding("edit_overlap", path, f"two edits of {uid} overlap", first[3], second[3])
            if any(f"{uid}.{number}" in self.placed for number in range(1, len(self.unit[uid]["parts"]) + 1)):
                bounds = part_bounds(self.raw(path)[0], self.unit[uid])
                for start, end, _after, operation in edits:
                    if not any(low <= start and end <= high for low, high in bounds):
                        self.finding("edit_parts", path, f"an edit of {uid} crosses a part boundary", operation)

    def collisions(self):
        """Paths staging cannot hold together: two that differ only by case, or a file another path uses as a folder.
        A path already found reserved is left out."""

        operations = {**{path: [operation] for path, operation in self.paths.items()},
                      **{path: [operation] for path, operation in self.routers.items()}}
        paths = sorted({*self.paths, *self.routers, *generated(self.roots)} - self.refused)
        folded = {}
        for path in paths:
            folded.setdefault(path.casefold(), []).append(path)
        for group in folded.values():
            if len(group) > 1:
                self.finding("case_collision", group[0], f"differs only by case from {', '.join(group[1:])}",
                             *[item for path in group for item in operations.get(path, [])])
        for path in paths:
            folder = posixpath.dirname(path)
            while folder:
                for other in folded.get(folder.casefold(), []):
                    self.finding("prefix_collision", path, f"{other} is a file", *operations.get(path, []),
                                 *operations.get(other, []))
                folder = posixpath.dirname(folder)

    def run(self):
        self.profile()
        self.retirements()
        self.repairs()
        self.removals()
        self.outputs()
        self.declared_areas()
        self.placement()
        self.coverage()
        self.overlaps()
        self.collisions()
        return sorted(self.found, key=lambda item: (item["path"], item["code"], item["detail"]))


def validate(inventory, value, evidence):
    """The sealed proposal of one round and its structural findings.

    ``evidence`` maps each evidence ID a repair may cite to the unit an engine finding is about, or to None for an
    imported or captured item.
    """

    checked(inventory, "inventory")
    _shape(value)
    require(isinstance(evidence, dict), "contract", "evidence must map IDs to units")
    found = _Check(inventory, value, evidence).run()
    return seal("proposal", inventory_digest=inventory["digest"], **value), found


def fixed(inventory):
    """The operations each file's role decides, which every proposal holds.

    A readme, license or template file stays whole at its own path. A topic catalog and a language selector, a file
    named as the root's selector anywhere in a reference tree, retire, since the skill profile regenerates them, and
    so does an entrypoint's front matter. Each publication marker line a Markdown file holds, a one-line quote, is
    removed.
    """

    checked(inventory, "inventory")
    outputs, retirements, removals = [], [], []
    for source in inventory["sources"]:
        path, role = source["path"], source["role"]
        selector = posixpath.basename(path) == skill_profile.selector_name() and "references" in path.split("/")[:-1]
        if role in ("readme", "license", "template"):
            outputs.append({"path": path, "units": [unit["id"] for unit in source["units"]], "summary": None})
        elif role == "catalog" or selector:
            reason = FIXED_REASONS["catalog" if role == "catalog" else "selector"]
            retirements.append({"target": path, "kind": "navigation", "reason": reason})
        elif role == "entrypoint":
            retirements += [{"target": unit["id"], "kind": "navigation", "reason": FIXED_REASONS["front_matter"]}
                            for unit in source["units"] if unit["kind"] == "front_matter"]
        elif role == "markdown":
            raw = source_bytes(source)
            contents = physical_lines(raw)[1]
            for block in source["blocks"]:
                line = contents[block["line"]].rstrip(" \t")
                if (block["kind"] != "blockquote" or b"\n" in raw[block["start"]:block["end"]].strip()
                        or not clutter.staging_marker(line.strip())):
                    continue
                unit = next(unit for unit in source["units"] if unit["start"] <= block["start"] < unit["end"])
                removals.append({"unit": unit["id"], "line": line, "kind": MARKER, "reason": FIXED_REASONS[MARKER],
                                 "at": block["line"]})
    return {"outputs": outputs, "retirements": retirements, "removals": removals}


def unit_edits(inventory, retirements, repairs, removals):
    """Each unit's edits from these operations alone, as ``edits`` gives them, with the findings about them: the
    retirement, repair and removal checks and the overlaps, which a step uses on its own operations before any output
    exists. With no output, a title must stand at the top of its source."""

    checked(inventory, "inventory")
    value = {"round": 1, "outputs": [], "areas": [], "repairs": list(repairs), "retirements": list(retirements),
             "removals": list(removals), "profile": None}
    check = _Check(inventory, value, None)
    check.retirements()
    check.repairs()
    check.removals()
    check.overlaps()
    found = sorted(check.found, key=lambda item: (item["path"], item["code"], item["detail"]))
    return {uid: sorted(items) for uid, items in check.edits.items()}, found


def edits(inventory, proposal):
    """From a proposal with no findings: each unit's removals and repairs as (start, end, replacement, operation) in
    its text, in order, where the operation is ("removals" or "repairs", its index); each restructured unit's parts;
    and each unit's 0-based source lines that removals took, with the blank lines after them."""

    checked(inventory, "inventory")
    checked(proposal, "proposal")
    require(proposal["inventory_digest"] == inventory["digest"], "stale", "The proposal is of another inventory")
    check = _Check(inventory, {key: proposal[key] for key in ("round", *OPERATIONS, "profile")}, None)
    require(not check.run(), "proposal", "A proposal with findings never renders")
    changes = {uid: sorted(items) for uid, items in check.edits.items()}
    pieces = {item["unit"]: list(item["parts"]) for item in proposal["repairs"] if item["kind"] == "restructure"}
    return changes, pieces, {uid: sorted(lines) for uid, lines in check.removed.items()}
