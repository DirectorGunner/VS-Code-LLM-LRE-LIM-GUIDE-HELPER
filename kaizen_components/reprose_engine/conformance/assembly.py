"""Assembly: one round's operations put together from the engine's own, the repairs and the decompose answers, and each
unit's text as the decompose step reads it.

- ``states`` gives each unit of a Markdown file its text and lines after given removals and repairs, as an output
  would hold it, with the findings about those operations: what a decompose request shows and what the engine's
  split measures.
- ``splits``, after round 1's repairs, gives an ``oversized_unit`` finding for each Markdown unit over the line limit
  with no parts, and the engine's restructure of each one it can split (``splitting``), citing that finding. A unit
  over the limit that it cannot split stays whole.
- ``assemble`` makes one round's proposal value: the fixed operations, the engine's removals, retirements and
  restructures, round 1's kept repairs and the latest answer of every decompose batch, leaving out a repair, removal or
  restructure of a unit the proposal retires, which changes no output. It records the origin of each operation, so a
  finding goes back to the batch behind it, and the batch that gave the profile values. An area two batches declare
  keeps the first declaration.
- ``titles`` adds, for each Markdown output whose first reference is a whole unit, a ``title`` removal of the heading
  it begins with when that heading is a level-one title, when its words are the filename's words, or when a decompose
  answer names the output, and when nothing above it stays and no edit touches it; then of each heading right below a
  removed one whose words are the filename's words, such as a section heading under a page title. When every line of
  the output's first unit leaves, such as a breadcrumb the engine removes, the top passes to the next unit, while the
  output holds its source's units in order from the source's top. A heading the engine cannot remove there stays as it
  is, with no finding, so a decompose round never waits on it.
"""

import bisect
import posixpath

from . import splitting
from . import proposal as operations
from .clutter import anchors_only, words
from .inventory import PARSED, source_bytes
from .markdown import physical_lines
from .render import apply, reference
from .units import content_lines

# The origin of an operation no batch made: the inventory's roles fix it or the engine made it.
FIXED = ("fixed", "")
# What ``_top_heading`` gives for a unit none of whose lines stays.
EMPTY = "empty"
SPLIT_REASON = ("The unit holds more lines than the line limit; the engine split it at safe points so each part fits, "
                "closing and opening a fence again around each cut inside code.")


def _line(raw, offset):
    """The 1-based physical line an offset of a file sits on."""

    return bisect.bisect_right(physical_lines(raw)[0], offset)


def states(inventory, retirements, repairs, removals):
    """Each Markdown unit's ``{text, lines}`` after these operations, by unit ID, and the findings about them."""

    edits, found = operations.unit_edits(inventory, retirements, repairs, removals)
    result = {}
    for source in inventory["sources"]:
        if source["role"] not in PARSED:
            continue
        raw = source_bytes(source)
        for unit in source["units"]:
            text = apply(operations.unit_text(raw, unit), edits.get(unit["id"], []))
            result[unit["id"]] = {"text": text, "lines": content_lines(text.encode("utf-8"))}
    return result, found


def splits(inventory, unit_states, retired):
    """The ``oversized_unit`` findings, numbered ``o<N>``, and the engine's restructures that cite them."""

    limit = inventory["policy"]["max_lines"]
    findings, restructures = [], []
    for source in inventory["sources"]:
        if source["role"] not in PARSED:
            continue
        raw = source_bytes(source)
        for unit in source["units"]:
            state = unit_states.get(unit["id"])
            if (state is None or unit["kind"] == "front_matter" or unit["parts"] or unit["id"] in retired
                    or state["lines"] <= limit):
                continue
            identifier = f"o{len(findings) + 1}"
            findings.append({"id": identifier, "code": "oversized_unit", "path": source["path"],
                             "offset": unit["start"], "line": _line(raw, unit["start"]), "unit": unit["id"],
                             "detail": f"one {unit['kind']} unit of {state['lines']} lines after its repairs; the line "
                                       f"limit is {limit}"})
            pieces = splitting.parts(state["text"], limit)
            if pieces is not None:
                restructures.append({"unit": unit["id"], "kind": "restructure", "before": None, "after": None,
                                     "parts": pieces, "reason": SPLIT_REASON, "evidence": [identifier], "at": None})
    return findings, restructures


def retired_units(inventory, retirements):
    """Every unit these retirements take."""

    by_path = {source["path"]: source for source in inventory["sources"]}
    found = set()
    for item in retirements:
        source = by_path.get(item["target"])
        found.update([unit["id"] for unit in source["units"]] if source else [item["target"]])
    return found


def residual_retirements(inventory, automatic, offered):
    """Keep only offered coverage outside automatic policy; competing offered operations stay independently checked."""

    owned = retired_units(inventory, automatic)
    targets = {item["target"] for item in automatic}
    by_path = {source["path"]: source for source in inventory["sources"]}
    for item in offered:
        target = item["target"]
        if target in owned or target in targets:
            continue
        source = by_path.get(target)
        if source is not None and any(unit["id"] in owned for unit in source["units"]):
            for unit in source["units"]:
                if unit["id"] not in owned:
                    yield {**item, "target": unit["id"]}
        else:
            yield item


def assemble(inventory, number, engine, repaired, decomposed):
    """One round's proposal value with its title removals, the origin of each operation (``FIXED`` or the batch's
    kind and name) and the batch that gave the profile values, or None when no batch gave them.

    ``engine`` is the engine artifact, ``repaired`` round 1's repair batches and ``decomposed`` the latest answer of
    each decompose batch, both by batch name."""

    fixed = operations.fixed(inventory)
    value = {"round": number, **{name: [] for name in operations.OPERATIONS}, "profile": None}
    origins = {name: [] for name in operations.OPERATIONS}
    profile, named = None, set()

    def add(name, item, origin):
        value[name].append(item)
        origins[name].append(origin)

    for name in ("outputs", "retirements"):
        for item in fixed[name]:
            add(name, item, FIXED)
    for item in residual_retirements(inventory, fixed["retirements"], engine["retirements"]):
        add("retirements", item, FIXED)
    automatic = list(value["retirements"])
    fixed_outputs = {item["path"]: item["units"] for item in fixed["outputs"]}
    declared = set()
    for batch, artifact in decomposed.items():
        answer, origin = artifact["answer"], ("decompose", batch)
        for item in answer["outputs"]:
            if fixed_outputs.get(item["path"]) != item["units"]:
                add("outputs", item, origin)
        for item in residual_retirements(inventory, automatic, answer["retirements"]):
            add("retirements", item, origin)
        for item in answer["areas"]:
            if item["path"] not in declared:
                declared.add(item["path"])
                add("areas", item, origin)
        named.update(answer["titles"])
        if answer["profile"] is not None and value["profile"] is None:
            value["profile"], profile = answer["profile"], batch
    gone = retired_units(inventory, value["retirements"])
    for item in [*fixed["removals"], *engine["removals"]]:
        if item["unit"] not in gone:
            add("removals", item, FIXED)
    for batch, artifact in repaired.items():
        for item in artifact["answer"]["repairs"]:
            if item["unit"] not in gone:
                add("repairs", item, ("repair", batch))
    for item in engine["repairs"]:
        if item["unit"] not in gone:
            add("repairs", item, FIXED)
    for item in titles(inventory, value, named):
        add("removals", item, FIXED)
    return value, origins, profile


def titles(inventory, value, named):
    """The title removals of a proposal value's Markdown outputs, as ``assemble`` describes them."""

    edits, _found = operations.unit_edits(inventory, value["retirements"], value["repairs"], value["removals"])
    restructured = {item["unit"] for item in value["repairs"] if item["kind"] == "restructure"}
    fixed = {item["path"] for item in operations.fixed(inventory)["outputs"]}
    owner = {unit["id"]: source for source in inventory["sources"] if source["role"] in PARSED
             for unit in source["units"]}
    found = []
    for output in value["outputs"]:
        path = output["path"]
        if not path.endswith(".md") or path in fixed or not output["units"]:
            continue
        tops = leading(output["units"], owner, restructured)
        if not tops:
            continue
        stem = words(posixpath.splitext(posixpath.basename(path))[0])
        contents, first, stop = physical_lines(source_bytes(owner[tops[0]]))[1], True, False
        for uid in tops:
            unit_edits = list(edits.get(uid, []))
            while True:
                line = _top_heading(owner[uid], owner[uid]["units"], uid, unit_edits)
                if line == EMPTY:
                    break
                if line is None:
                    stop = True
                    break
                number, block, low, high = line
                if not (words(block["text"]) == stem or first and (block["level"] == 1 or path in named)):
                    stop = True
                    break
                found.append({"unit": uid, "line": contents[number].rstrip(" \t"), "kind": "title",
                              "reason": operations.FIXED_REASONS["title"], "at": number})
                unit_edits.append((low, high, "", ("removals", None)))
                first = False
            if stop:
                break
    return found


def leading(refs, owner, restructured):
    """The units whose lines may stand at the top of an output: its first reference when it is a whole Markdown unit,
    then, when that unit begins its source, each next reference while it is the source's next whole unit, since the
    top of the file passes on while every line of a unit leaves. None when the output begins with a part."""

    uid, part, piece = reference(refs[0])
    if part is not None or piece is not None or uid not in owner or uid in restructured:
        return []
    ids = [unit["id"] for unit in owner[uid]["units"]]
    found = [uid]
    if ids[0] != uid:
        return found
    for position, ref in enumerate(refs[1:], start=1):
        uid, part, piece = reference(ref)
        if (part is not None or piece is not None or position >= len(ids) or uid != ids[position]
                or uid in restructured):
            break
        found.append(uid)
    return found


def _top_heading(source, units, uid, unit_edits):
    """The line and heading block a unit begins with, once its blank, anchor and removed lines are passed, when no edit
    touches that heading, with the range of the unit's text a removal of it takes: the heading's lines and the blank
    lines after them; ``EMPTY`` when no line of the unit stays; else None."""

    unit = next(item for item in units if item["id"] == uid)
    raw = source_bytes(source)
    offsets, contents = physical_lines(raw)
    starts = {block["line"]: block for block in source["blocks"]}
    first = bisect.bisect_right(offsets, unit["start"]) - 1
    removed = [(start, end) for start, end, replacement, _operation in unit_edits if replacement == ""]
    for number in range(first, len(offsets)):
        if offsets[number] >= unit["end"]:
            return EMPTY
        low = operations.position(raw, unit, offsets[number])
        high = operations.position(raw, unit, offsets[number + 1]) if number + 1 < len(offsets) else low + len(
            contents[number])
        if not contents[number].strip() or anchors_only(contents[number]) or any(
                start <= low and high <= end for start, end in removed):
            continue
        block = starts.get(number)
        if block is None or block["kind"] != "heading":
            return None
        # The removal takes the heading's lines and the blank lines after them, so no edit may touch either.
        stop = number
        while stop < len(offsets) and offsets[stop] < block["end"] and contents[stop].strip():
            stop += 1
        while stop < len(offsets) and offsets[stop] < unit["end"] and not contents[stop].strip():
            stop += 1
        top = (operations.position(raw, unit, offsets[stop]) if stop < len(offsets) and offsets[stop] < unit["end"]
               else len(operations.unit_text(raw, unit)))
        if any(start < top and low < end for start, end, _replacement, _operation in unit_edits):
            return None
        return number, block, low, top
    return EMPTY
