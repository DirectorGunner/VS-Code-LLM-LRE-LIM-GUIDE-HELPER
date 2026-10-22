"""Model requests: what the repair, decompose and review steps of conformance send the model.

Each request is built from the campaign's sealed artifacts alone, so a step that runs again sends the same facts: the
inventory, the engine's own operations (``engine.json``), the latest answer of each batch (``latest``), the audit's
findings, the evidence items and, for review, the staged candidate.

- A repair request holds one batch's findings, the units they are about as the source holds them with the lines the
  engine removes from them and the fences it labels in them, the evidence a repair may cite and, when the step asks
  again, its previous repairs with what was refused.
- A decompose request holds one batch's files with each unit as an output would hold it, after the engine's removals
  and labels and the kept repairs, with its lines; the whole tree; the areas other batches declared; the operations
  each file's role fixes and the engine's own; the parts of each unit the engine split; the reference paths that files
  kept whole link and, for the batch asked for them, what the profile values are drawn from.
- A review request holds the candidate's tree with each file's summary, the full text of every source page its items
  come from, and each item with the facts it needs (``contexts``) and its earlier decision with what became of its
  fixes.
"""

import posixpath
import re
from datetime import datetime, timezone

from kaizen_components.paths import shown_path

from . import assembly, code_syntax, fixes, markdown, navigation, proposal, render, service, skill_profile
from . import inventory as inventories
from .contracts import Failure, checked, load_json, require
from .inventory import PARSED, product_roots, source_bytes
from .units import content_lines

# A step's subject: ``round-<N>`` for a round's prepare, ``round-<N>/batch-<NN>`` for a batch,
# ``round-1/repairs`` for the prepare after the repairs and ``round-<N>/review`` for the prepare that records a review.
# A review batch whose call timed out is split into halves named for it, ``batch-<NN>-1`` and ``batch-<NN>-2``.
SUBJECT = re.compile(r"round-([1-9][0-9]*)(?:/(batch-[0-9]{2,}(?:-[12])*|review|repairs))?")


def batch_number(batch):
    """A batch's numbers in order, from its name ``batch-<NN>`` and the halves of any split, for sorting."""

    return tuple(int(part) for part in batch.split("-")[1:])


def read(folder, name, kind):
    """One artifact of a campaign's conformance folder, made by the running implementation."""

    file = folder / name
    require(file.is_file(), "artifact_missing", f"{kind}: {shown_path(file)}")
    return checked(load_json(file), kind)


def latest(folder, kind, last, inventory):
    """The latest answer of each decompose or repair batch in the rounds up to ``last``, in batch order, each
    refused unless the running implementation made it of this inventory."""

    found = {}
    base = folder / kind
    for file in base.glob("round-*/batch-*.json") if base.is_dir() else ():
        name = SUBJECT.fullmatch(f"{file.parent.name}/{file.stem}")
        if name is None or int(name.group(1)) > last:
            continue
        number, batch = int(name.group(1)), name.group(2)
        if batch not in found or number > found[batch][0]:
            found[batch] = (number, file)
    answers = {}
    for batch in sorted(found, key=batch_number):
        artifact = checked(load_json(found[batch][1]), kind)
        require(artifact["inventory_digest"] == inventory["digest"], "stale", f"{kind} {batch} is of another inventory")
        answers[batch] = artifact
    return answers


def engine_repairs(engine):
    """The engine's automatic repairs before oversized-unit restructuring."""

    return [item for item in engine["repairs"] if item["kind"] in ("label", "content")]


def kept_repairs(folder, inventory):
    """Round 1's repairs as proposal repairs: the engine's automatic repairs, then each batch's kept repairs in
    batch order."""

    return [*engine_repairs(read(folder, "engine.json", "engine")),
            *(item for artifact in latest(folder, "repair", 1, inventory).values()
              for item in artifact["answer"]["repairs"])]


def unit_states(folder, inventory):
    """Each Markdown unit's text and lines after the fixed and engine removals and round 1's repairs, the engine's
    labels among them."""

    fixed, engine = proposal.fixed(inventory), read(folder, "engine.json", "engine")
    found, _problems = assembly.states(inventory, [*fixed["retirements"], *engine["retirements"]],
                                       kept_repairs(folder, inventory), [*fixed["removals"], *engine["removals"]])
    return found


def _links(inventory, fixed):
    """The reference paths the Markdown files kept whole link, without fragments."""

    by_path = {source["path"]: source for source in inventory["sources"]}
    found = set()
    for item in fixed["outputs"]:
        if not item["path"].lower().endswith(".md"):
            continue
        try:
            destinations = navigation.routes(source_bytes(by_path[item["path"]]))
        except Failure:
            continue
        for url, _line in destinations:
            state, place = navigation.resolve(item["path"], url)
            if state == "local" and place is not None and "/references/" in f"/{place[0]}":
                found.add(place[0])
    return found


def _translations(paths):
    """The translation folders a tree holds: ``references/<tag>/`` folders of a skill root whose files mirror English
    reference paths."""

    held, found = set(paths), set()
    for root in ["", *product_roots(paths)]:
        prefix = f"{root}/references/" if root else "references/"
        for path in paths:
            head, _, rest = path[len(prefix):].partition("/") if path.startswith(prefix) else ("", "", "")
            if rest and proposal.TAG.fullmatch(head) and prefix + rest in held:
                found.add(prefix + head)
    return sorted(found)


def _supported_profile(values):
    """Profile values as the selected format renders them, with declared metadata exclusions applied."""

    return {**values, "metadata": {key: value for key, value in values["metadata"].items()
                                  if key not in skill_profile.retired_metadata()}}


def profile_sources(inventory, root=""):
    """Original entrypoint and source-link evidence for a generated profile, including a collection's README."""

    prefix = root + "/" if root else ""
    held = {source["path"] for source in inventory["sources"]}
    return [path for path in dict.fromkeys((prefix + "SKILL.md", prefix + "README.md", "README.md")) if path in held]


def _profile(inventory):
    """What the batch asked for the profile values reads: the main entrypoint's front matter, the separate product
    roots, the translation folders and today's UTC date."""

    paths = [source["path"] for source in inventory["sources"]]
    entry = next((source for source in inventory["sources"] if source["path"] == "SKILL.md"
                  and source["role"] == "entrypoint"), None)
    front = None if entry is None else next((proposal.unit_text(source_bytes(entry), unit) for unit in entry["units"]
                                             if unit["kind"] == "front_matter"), None)
    return {"front_matter": front, "product_roots": product_roots(paths), "translations": _translations(paths),
            "today": datetime.now(timezone.utc).date().isoformat(),
            "retired_metadata": sorted(skill_profile.retired_metadata())}


def _source(source, states):
    """One file of a decompose batch with its units as an output would hold them."""

    parsed = source["role"] in PARSED
    return {"path": source["path"], "role": source["role"], "units": [
        {"id": unit["id"], "kind": unit["kind"],
         "lines": states[unit["id"]]["lines"] if parsed else unit["lines"],
         "text": states[unit["id"]]["text"] if parsed else None,
         "headings": ["#" * item["level"] + " " + item["text"] for item in unit["ancestry"]],
         "parts": [{"id": part["id"], "lines": part["lines"]} for part in unit["parts"]],
         "code": [{"language": item["language"], "class": item["class"]} for item in unit["code"]]}
        for unit in source["units"]]}


def decompose(folder, inventory, round_number, batch, detail):
    """One decompose batch's request. ``detail`` is its task's: the batch's ``sources``, whether it is asked for the
    profile values (``profile``) and the ``findings`` a correction round sends back to it. ``areas`` lists the areas
    other batches hold. An area several batches declare is held by the lowest-numbered of them, so batches answering
    a correction round at the same time keep exactly one declaration of it: the holder's request does not list it,
    and every other batch's does. ``previous`` is the batch's latest answer, which a correction round's findings are
    about, or None in its first round. Each link a kept file makes goes to the batch placing its target, and a link to
    a path no source holds to the batch asked for the profile values."""

    sources, asked = detail["sources"], detail["profile"]
    by_path = {source["path"]: source for source in inventory["sources"]}
    roots = product_roots(by_path)
    fixed, engine = proposal.fixed(inventory), read(folder, "engine.json", "engine")
    states = unit_states(folder, inventory)
    answers = latest(folder, "decompose", round_number, inventory)
    holders = {}
    for name, artifact in answers.items():
        for item in artifact["answer"]["areas"]:
            holders.setdefault(item["path"], (name, item))
    areas = [item for name, item in holders.values() if name != batch]
    units = {unit["id"] for path in sources for unit in by_path[path]["units"]}
    restructures = [{"unit": item["unit"], "parts": [{"id": f"{item['unit']}-r{number}",
                                                      "lines": content_lines(part.encode("utf-8"))}
                                                     for number, part in enumerate(item["parts"], start=1)]}
                    for item in engine["repairs"] if item["kind"] == "restructure" and item["unit"] in units]
    links = sorted(target for target in _links(inventory, fixed)
                   if target in sources or (asked and target not in by_path))
    retired = [item for item in [*fixed["retirements"], *engine["retirements"]]
               if item["target"] in sources or item["target"] in units]
    removed = [{key: item[key] for key in ("unit", "kind", "line")}
               for item in [*fixed["removals"], *engine["removals"]] if item["unit"] in units]
    return {"round": round_number, "batch": batch, "skill": inventory["skill"],
            "line_limit": inventory["policy"]["max_lines"],
            "tree": [{"path": item["path"], "role": item["role"], "lines": item["lines"]}
                     for item in inventory["sources"]],
            "areas": areas, "product_roots": roots,
            "sources": [dict(_source(by_path[path], states),
                             product_root=path.split("/", 1)[0] if path.split("/", 1)[0] in roots else "")
                        for path in sources],
            "fixed": {"outputs": fixed["outputs"], "retirements": retired, "removed": removed},
            "restructures": restructures, "links": links, "findings": detail["findings"],
            "previous": answers[batch]["answer"] if batch in answers else None,
            "profile": _profile(inventory) if asked else None}


def _unit(by_path, index, uid, removed, labels):
    """One unit a repair batch holds, as the model reads it, with the fences the engine labels in it, each by its
    1-based line of the unit's text."""

    path, unit = index[uid]
    text = None if unit["kind"] == "file" else proposal.unit_text(source_bytes(by_path[path]), unit)
    return {"id": uid, "path": path, "kind": unit["kind"], "text": text,
            "removed": [{key: item[key] for key in ("kind", "line")} for item in removed if item["unit"] == uid],
            "labelled": [{"line": text[:item["at"]].count("\n") + 1, "fence": item["after"], "reason": item["reason"]}
                         for item in labels if item["unit"] == uid and text is not None],
            "code": [{"language": item["language"], "class": item["class"], "parser": item["parser"]}
                     for item in unit["code"]]}


def repair(folder, campaign_id, inventory, round_number, batch, detail, previous, refusals=()):
    """One repair batch's request. ``detail`` is its task's: the batch's ``findings``. ``previous`` is empty in a
    batch's first call, or the repairs of its previous call that its checks refused, each with the reason.
    ``refusals`` is empty in a batch's first call, or the code blocks its kept label repairs name that their language's
    parser refuses, each with its unit, language, parser, message and first line of code."""

    findings = detail["findings"]
    by_path = {source["path"]: source for source in inventory["sources"]}
    index = inventories.unit_index(inventory)
    engine = read(folder, "engine.json", "engine")
    removed, labels = [*proposal.fixed(inventory)["removals"], *engine["removals"]], engine_repairs(engine)
    return {"round": round_number, "batch": batch, "line_limit": inventory["policy"]["max_lines"],
            "findings": [{key: item[key] for key in ("id", "code", "path", "unit", "line", "detail")}
                         for item in findings],
            "units": [_unit(by_path, index, uid, removed, labels)
                      for uid in dict.fromkeys(item["unit"] for item in findings)],
            "evidence": [{"id": item["id"], "unit": item["unit"]} for item in findings] + [
                {key: item[key] for key in ("id", "url", "locator", "excerpt")}
                for item in service.evidence(campaign_id)],
            "previous": previous, "refusals": list(refusals)}


def refused_blocks(text):
    """Each code block of a Markdown text that its own language's parser refuses: its language, parser and message,
    its content and its first line of code."""

    raw, found = text.encode("utf-8"), []
    for block in markdown.blocks(raw):
        if block["kind"] in ("fence", "code"):
            content = code_syntax.content(raw[block["start"]:block["end"]], block["kind"] == "fence",
                                          block.get("closed", True))
            result = code_syntax.classify(content, block.get("language", ""))
            if result["class"] == "unparsed" and result["parser"]:
                first = next((line for line in content.split("\n") if line.strip()), "")
                found.append({"language": result["language"], "parser": result["parser"], "detail": result["detail"],
                              "content": content, "code": first[:200]})
    return found


def _code(text):
    """Each code block of a Markdown text that its own language's parser refused, with the parser's message."""

    return [{"language": item["language"], "detail": item["detail"]} for item in refused_blocks(text)]


def _starts(layout, path, body):
    """Each reference of a Markdown output in order, with the line of its text where the reference begins, which a
    ``split`` or ``retire`` fix names."""

    found = {}
    for offset, _final, segment in layout.layout(path):
        if segment["role"] in render.PLACED:
            found.setdefault(segment["ref"], body.count("\n", 0, max(offset, 0)) + 1)
    return [{"ref": ref, "line": line} for ref, line in found.items()]


def contexts(inventory, value, candidate, files, items, engine):
    """The facts each review item needs, by item ID: ``value`` is the round's proposal, ``files`` the staged bytes of
    the candidate's files and ``engine`` the engine artifact, whose retirements are the engine's own."""

    index = inventories.unit_index(inventory)
    by_path = {source["path"]: source for source in inventory["sources"]}
    records = {record["path"]: record for record in candidate["outputs"]}
    fixed = proposal.fixed(inventory)["retirements"]
    profile = value["profile"]
    layout = fixes.Facts(inventory, value, candidate, files) if any(item["kind"] == "path" for item in items) else None

    def text(path):
        raw = files.get(path)
        return None if raw is None else raw.decode("utf-8", errors="replace")

    def unit_text(uid):
        path, unit = index[uid]
        return None if unit["kind"] == "file" else proposal.unit_text(source_bytes(by_path[path]), unit)

    def retirement(position):
        item = value["retirements"][position]
        body = unit_text(item["target"]) if item["target"] in index else None
        return {"target": item["target"], "kind": item["kind"], "reason": item["reason"],
                "by": "engine" if item in engine["retirements"] else "model", "text": body}

    found = {}
    for item in items:
        kind, listed, name = item["kind"], item["operations"], item["id"].split(":", 1)[-1]
        if kind == "profile":
            context = {"values": _supported_profile(
                {key: profile[key] for key in proposal.PROFILE if key != "product_roots"}),
                       "values_kind": "proposal", "sources": profile_sources(inventory),
                       "entrypoint": text("SKILL.md"), "retired_metadata": sorted(skill_profile.retired_metadata())}
        elif kind == "root":
            context = {"values": _supported_profile(next(root for root in profile["product_roots"]
                                                         if root["path"] == name)),
                       "values_kind": "proposal", "sources": profile_sources(inventory, name),
                       "entrypoint": text(f"{name}/SKILL.md"),
                       "retired_metadata": sorted(skill_profile.retired_metadata())}
        elif kind == "area":
            area = value["areas"][listed[0][1]]
            context = {"topic": area["topic"], "summary": area["summary"], "router": area["router"],
                       "holds": sorted(path for path in records if posixpath.dirname(path) == area["path"])}
        elif kind == "path":
            record = records[item["path"]]
            body = text(item["path"]) or ""
            context = {"text": body, "summary": record["summary"],
                       "sources": list(dict.fromkeys(piece["source"] for piece in record["segments"]
                                                     if piece["role"] in render.PLACED)),
                       "units": _starts(layout, item["path"], body) if layout is not None else [],
                       "removed": [{key: value["removals"][position][key] for key in ("unit", "kind", "line")}
                                   for listed_name, position in listed if listed_name == "removals"],
                       "repairs": [{key: value["repairs"][position][key]
                                    for key in ("unit", "kind", "before", "after", "reason")}
                                   for listed_name, position in listed if listed_name == "repairs"
                                   and value["repairs"][position]["kind"] != "restructure"],
                       "split": [value["repairs"][position]["unit"] for listed_name, position in listed
                                 if listed_name == "repairs" and value["repairs"][position]["kind"] == "restructure"],
                       "retired": [retirement(position) for listed_name, position in listed
                                   if listed_name == "retirements"],
                       "refused_code": _code(body), "lines": body.count("\n")}
        else:
            context = {"retired": [retirement(position) for _listed_name, position in listed],
                       "fixed": [entry["reason"] for entry in fixed if entry["target"] == item["path"]]}
        found[item["id"]] = context
    return found


def pages(inventory, items, facts):
    """The source pages a review batch's items come from, each with its full text as the inventory holds it."""

    by_path = {source["path"]: source for source in inventory["sources"]}
    wanted = []
    for item in items:
        if item["kind"] in {"path", "profile", "root"}:
            wanted += facts[item["id"]]["sources"]
        elif item["kind"] == "retirement":
            wanted.append(item["path"])
    return [{"path": path, "text": source_bytes(by_path[path]).decode("utf-8", errors="replace")
             if by_path[path]["role"] in PARSED or path.lower().endswith(".md") else None}
            for path in dict.fromkeys(wanted) if path in by_path]


def review_request(round_number, batch, inventory, value, candidate, items, facts, previous):
    """One review batch's request: the candidate's tree with each file's summary, the full text of the batch's source
    pages, and each item with its facts and, from earlier rounds, its decision and what became of its fixes."""

    summaries = {item["path"]: item["summary"] for item in value["outputs"]}
    return {"round": round_number, "batch": batch, "line_limit": inventory["policy"]["max_lines"],
            "tree": [{"path": record["path"], "summary": summaries.get(record["path"])}
                     for record in candidate["outputs"]],
            "areas": [{key: item[key] for key in ("path", "topic", "summary")} for item in value["areas"]],
            "sources": pages(inventory, items, facts),
            "items": [{"id": item["id"], "kind": item["kind"], "path": item["path"], "context": facts[item["id"]],
                       "previous": previous.get(item["id"])} for item in items]}
