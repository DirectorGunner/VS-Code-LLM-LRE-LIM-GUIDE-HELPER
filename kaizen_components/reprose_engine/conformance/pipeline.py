"""Pipeline: a campaign's conformance steps as tasks in the campaign database.

Conformance is part of every campaign. Its steps are tasks that controllers' workers claim like author tasks, so no
coordinator runs them: each step finishes in one transaction with the tasks that follow it (``tasks.finish`` with a
follow-up), and a step that waits for a group of tasks follows the last of them to finish. The transaction that
finishes a campaign's authoring queues its ``audit`` task, and so does a conformance start. Each model answer is
checked where it is made and asked again there, one writer owns each change, and no refusal sends the whole skill into
another round:

- ``audit`` snapshots the source root (``inventory.build``), records its source-defect findings, and records in
  ``engine.json`` the engine's removals and retirements of export residue (``clutter``) and its label repairs of the
  fences whose language the evidence settles (``code_language``). It queues round 1's repair batches of up to
  ``model_contract.REPAIR_FINDINGS`` findings, each unit's findings in one batch, leaving out retrieval corpora, the
  missing languages the engine's labels answer, units the fixed or engine retirements take and lines the fixed or
  engine removals take; with none, the ``prepare`` task ``round-1/repairs``.
- ``repair`` asks the runner model for one batch's repairs and checks each in its own task as the proposal and
  verification would, beside the engine's labels (``proposal.unit_edits``, ``verify.repair_problem``, the findings and
  evidence it cites, and a repaired link resolving), asking again about the refused ones with the reasons, up to
  ``REPAIR_ATTEMPTS`` calls.
  The code a kept label repair names is read under its new language with its unit's kept repairs, and code its parser
  refuses is listed once in the next call, so damage a missing language hid is repaired in round 1 too. A
  repair still refused is left out and its finding stays recorded. A broken inline link that no repair fixed loses its
  link markup and keeps its text, as the engine's content repair citing the finding.
- ``prepare`` ``round-1/repairs`` measures each unit after the engine's removals and labels and the kept repairs,
  records in ``engine.json`` beside the labels the engine's split of each unit over the line limit that holds code
  (``assembly.splits``), and queues round 1's decompose batches: the files the model places, up to
  ``model_contract.DECOMPOSE_LINES`` lines and ``BATCH_BYTES`` bytes each, the one holding the entrypoint asked for the
  profile values.
- ``decompose`` asks the runner model where one batch's units go and keeps its checked answer.
- ``prepare`` ``round-<N>`` follows the last decompose task of its round. It assembles the round's proposal
  (``assembly.assemble``), checks it (``proposal.validate``), renders and stages the candidate, and verifies it. A
  finding goes back to the decompose batch whose operations or paths it names, for a round of those batches alone, up
  to ``MAX_LAYOUT_ROUNDS``. A verified candidate goes to review in batches that keep the items of source pages sharing
  files together, so a batch carries the whole of each page once, within ``model_contract.REVIEW_ITEMS`` items and
  ``model_contract.REVIEW_BYTES`` bytes, so one call answers it within the call time limit.
- ``review`` asks the controller model to decide one batch's items against their whole source pages, each rejection
  with its fixes, checks each fix against the candidate after the item's earlier fixes (``fixes.check``) and tries it
  with them against the proposal, and asks again about the items with a refused fix, up to ``REVIEW_ATTEMPTS`` calls.
  A batch of more than one item whose call passed the call time limit finishes by queuing its halves in its place,
  ``batch-<NN>-1`` and ``batch-<NN>-2``, rather than sending the same request again; one item alone is released.
  The ``prepare`` task ``round-<N>/review`` follows the batches: it records the round's review, applies the kept fixes
  item by item, the items renaming an area folder last, adds the engine's title removals to each file a fix creates or
  renames, reverts an item whose fixes bring a finding to the proposal or its verification, giving it the finding,
  and verifies the new candidate as round ``N + 1``. The batching, the ordered fix check and the record step's
  application of fixes are in ``review_rounds``. That round's review asks only
  the items whose operations changed (``review.basis``), those a review rejected and new ones, each with its earlier
  decision and what became of its fixes; an accepted decision over the same operations carries over
  (``review/round-<N>/carried.json``). At most ``MAX_REVIEW_ROUNDS`` review rounds run.
- ``stage`` verifies the staged candidate once more and moves the campaign to ``review``, where it waits for the
  owner whatever its condition, since only a candidate whose every item is accepted can be approved.

A step records its own outcome (``run``), so one step's failure never stops other work: it finishes with the tasks
that follow it; an answer that breaks its contract adds a verdict, so the step runs again and is set aside at the
second; a model call its provider or environment stopped, or a file system error, releases it as an environment
failure, and a cancellation releases it cleanly; any other refusal sets it aside at once with the refusal. Every
artifact lives in the campaign's ``conformance/`` folder, sealed by the running implementation, and each step's task
detail is a dict, which a set-aside or release merges into.
"""

import posixpath
import re
import shutil
import uuid

from kaizen_components.paths import shown_error

from . import assembly, clutter, code_language, fixes, model_contract, model_requests, navigation, proposal, render
from . import example_order, identity, review, review_rounds, service, skill_profile
from . import inventory as inventories
from . import verify as verification_check
from .contracts import Failure, checked, load_json, require, seal, sha
from .deployment import STAGED
from .inventory import PARSED, catalog_file, source_bytes
from .model_requests import SUBJECT, batch_number, latest
from .paths import artifacts, within, write_bytes, write_json

# Decompose rounds one campaign's placement may take, the first included: each round re-answers only the batches with
# findings, and the repairs and the engine's splits come before the first, so units no longer change size.
MAX_LAYOUT_ROUNDS = 6
# Review rounds one campaign may take: a round's fixes are applied and verified by the engine, and the next round asks
# only the items they changed and those still rejected.
MAX_REVIEW_ROUNDS = 4
# Calls one repair or review batch may make: its first answer and two more about what its checks refused.
REPAIR_ATTEMPTS = 3
REVIEW_ATTEMPTS = 3
# The task kinds a controller's workers claim for conformance, and those whose steps call the model.
STEP_KINDS = ("audit", "decompose", "repair", "prepare", "review", "stage")
MODEL_KINDS = ("decompose", "repair", "review")
# The most source bytes one decompose batch carries, so its request stays under ``model_contract.REQUEST_BYTES``.
BATCH_BYTES = model_contract.REQUEST_BYTES // 2
# Findings no repair answers: the decompose step retires retrieval corpora.
UNREPAIRED = ("retrieval_artifact",)
# Verification findings no correction round can fix: stale or broken artifacts and a changed source.
FAULT_CODES = ("artifact", "stale", "source_changed", "candidate_mismatch", "staged_missing", "staged_extra",
               "staged_mismatch", "accounting")
FAULT_PATHS = ("inventory", "proposal", "candidate")
FIXED = assembly.FIXED
UNLINK_REASON = "The link points to nothing in the skill, so its text stays without the link."
# What a repair request says of each code block a kept label repair names that its parser refuses.
REFUSAL_KEYS = ("unit", "language", "parser", "detail", "code")


class _Interrupted(Exception):
    """A model call its provider or environment stopped, not the step's own request."""


class _TimedOut(_Interrupted):
    """A model call its provider stopped at the call time limit."""


def _subject(number, batch):
    return f"round-{number}/{batch}"


def _queue(queued, stage=None):
    return {"group": None, "tasks": queued, "stage": stage}


def _group(kinds, number, then):
    """The follow-up of one task of a round's group: ``then`` once every task of the group is done."""

    return {"group": {"kinds": list(kinds), "prefix": f"round-{number}/"}, "tasks": [then], "stage": None}


def _staging():
    return _queue([["stage", "stage", {}]])


class _Step:
    """One claimed step: its task, round, batch, task detail, artifacts folder and model caller."""

    def __init__(self, task, caller, path):
        self.task, self.caller, self.path = task, caller, path
        self.folder = artifacts(task.campaign_id)
        self.detail = task.detail if isinstance(task.detail, dict) else {}
        found = SUBJECT.fullmatch(task.subject)
        self.round = int(found.group(1)) if found else 0
        self.batch = found.group(2) if found else None
        if task.kind in ("audit", "stage"):
            shaped = task.subject == task.kind
        elif task.kind in MODEL_KINDS:
            shaped = found is not None and (self.batch or "").startswith("batch-")
        else:
            shaped = found is not None and (self.batch in (None, "review") or (
                self.batch == "repairs" and self.round == 1))
        require(shaped, "subject", f"{task.kind} {task.subject}")

    def read(self, name, kind):
        return model_requests.read(self.folder, name, kind)

    def call(self, role, request):
        require(self.caller is not None, "model_caller", f"a {role} step needs a model caller")
        try:
            identity.assert_current()
            answer = self.caller.call(role, request, task_id=self.task.task_id)
            identity.assert_current()
            return answer
        except Failure:
            raise
        except Exception as exc:
            cancelled = getattr(self.caller, "_cancel", None)
            if cancelled is not None and cancelled.is_set():
                raise Failure("cancelled", f"{role} {self.task.subject}") from exc
            failure = _TimedOut if getattr(exc, "failure_kind", None) == "timeout" else _Interrupted
            raise failure(f"{type(exc).__name__}: {shown_error(exc)}") from exc


def _decompose_batches(inventory):
    """Round 1's decompose batches, each the paths of consecutive files the model places, and the batch asked for the
    profile values: the one holding the main entrypoint, else the first."""

    fixed = proposal.fixed(inventory)
    settled = {item["path"] for item in fixed["outputs"]} | {item["target"] for item in fixed["retirements"]}
    batches, lines, size = [[]], 0, 0
    for source in inventory["sources"]:
        if source["path"] in settled:
            continue
        weight, bulk = (source["lines"], source["size"]) if source["role"] in PARSED else (1, 0)
        if batches[-1] and (lines + weight > model_contract.DECOMPOSE_LINES or size + bulk > BATCH_BYTES):
            batches.append([])
            lines = size = 0
        batches[-1].append(source["path"])
        lines, size = lines + weight, size + bulk
    named = [(f"batch-{index:02d}", paths) for index, paths in enumerate(batches, start=1)]
    return named, next((batch for batch, paths in named if "SKILL.md" in paths), named[0][0])


def _repair_batches(findings):
    """Repair batches of up to ``model_contract.REPAIR_FINDINGS`` findings, each unit's findings in one batch."""

    by_unit = {}
    for item in findings:
        by_unit.setdefault(item["unit"], []).append(item)
    batches = []
    for items in by_unit.values():
        if batches and len(batches[-1]) + len(items) <= model_contract.REPAIR_FINDINGS:
            batches[-1] += items
        else:
            batches.append(list(items))
    return [(f"batch-{index:02d}", items) for index, items in enumerate(batches, start=1)]


def _audit(step):
    limit = skill_profile.data()["max_lines"]
    inventory = inventories.build(step.task.campaign_id, {"profile": "skill", "max_lines": limit}, path=step.path)
    order = {source["path"]: index for index, source in enumerate(inventory["sources"])}
    found = sorted(inventories.findings(inventory),
                   key=lambda item: (order[item["path"]], item["line"], item["offset"], item["code"]))
    findings = [{"id": f"f{index}", **item} for index, item in enumerate(found, start=1)]
    write_json(step.folder / "inventory.json", inventory)
    write_json(step.folder / "audit.json", seal("audit", inventory_digest=inventory["digest"], findings=findings))
    residue, labels = clutter.operations(inventory), code_language.repairs(inventory, findings)
    fixed = proposal.fixed(inventory)
    blocked = {item["unit"] for item in [*findings, *labels, *fixed["removals"], *residue["removals"]]}
    blocked.update(assembly.retired_units(inventory, [*fixed["retirements"], *residue["retirements"]]))
    order_findings, ordered, ordering = example_order.operations(inventory, blocked)
    write_json(step.folder / "engine.json", seal("engine", inventory_digest=inventory["digest"],
                                                 removals=residue["removals"], retirements=residue["retirements"],
                                                 repairs=[*labels, *ordered], findings=order_findings))
    index = inventories.unit_index(inventory)
    gone = assembly.retired_units(inventory, [*fixed["retirements"], *residue["retirements"]])
    removed = {(index[item["unit"]][0], item["at"]) for item in [*fixed["removals"], *residue["removals"]]}
    # A fence the engine labels needs no repair batch for its missing language.
    answered = {key for item in labels for key in item["evidence"]}
    batches = _repair_batches([item for item in findings if item["code"] not in UNREPAIRED
                               and item["id"] not in answered and item["unit"] not in gone
                               and (item["path"], item["line"] - 1) not in removed])
    queued = [["repair", _subject(1, batch), {"findings": items}] for batch, items in batches]
    return ({"inventory_digest": inventory["digest"], "sources": len(inventory["sources"]), "findings": len(findings),
             "removals": len(residue["removals"]), "retirements": len(residue["retirements"]), "labels": len(labels),
             "repair": len(batches), "example_order": ordering},
            _queue(queued or [["prepare", "round-1/repairs", {}]]))


def _unit_text(inventory, uid):
    path, unit = inventories.unit_index(inventory)[uid]
    source = next(source for source in inventory["sources"] if source["path"] == path)
    return path, proposal.unit_text(source_bytes(source), unit)


def _still_broken(inventory, kept, retirements, removals, finding):
    """Whether a broken link's destination still points nowhere in its source once these repairs apply."""

    edits, _found = proposal.unit_edits(inventory, retirements, kept, removals)
    tree = {source["path"]: source_bytes(source) for source in inventory["sources"]}
    source = next(source for source in inventory["sources"] if source["path"] == finding["path"])
    raw = source_bytes(source)
    tree[source["path"]] = "".join(render.apply(proposal.unit_text(raw, unit), edits.get(unit["id"], []))
                                   for unit in source["units"]).encode("utf-8")
    url = finding["detail"].split(" ", 1)[0]
    return any(reason.split(" ", 1)[0] == url for _line, reason in navigation.broken(source["path"], tree))


def _repair_problems(inventory, findings, evidence, retirements, removals, kept, offered):
    """Why each offered repair is refused, or None: a unit outside the batch, a citation of no finding about its unit
    and no evidence item, a content repair citing nothing, a proposal check of it beside the kept repairs and the
    engine's removals, its kind's rule, or a link it repairs that still points nowhere."""

    about = {item["id"]: item["unit"] for item in findings}
    problems = []
    for item in offered:
        bad = [key for key in item["evidence"] if about.get(key) != item["unit"] and key not in evidence]
        if item["unit"] not in about.values():
            problems.append("it names a unit outside the batch")
        elif bad:
            problems.append(f"it cites {', '.join(bad)}, no finding about its unit and no evidence item")
        elif item["kind"] == "content" and not item["evidence"]:
            problems.append("a content repair cites the finding it repairs")
        else:
            problems.append(None)
    standing = [index for index, problem in enumerate(problems) if problem is None]
    _edits, found = proposal.unit_edits(inventory, retirements, [*kept, *(offered[i] for i in standing)], removals)
    for finding in found:
        for name, index in finding["operations"]:
            if name == "repairs" and index >= len(kept) and problems[standing[index - len(kept)]] is None:
                problems[standing[index - len(kept)]] = finding["detail"]
    for index in standing:
        if problems[index] is None:
            item = offered[index]
            text = _unit_text(inventory, item["unit"])[1]
            problem = verification_check.repair_problem(text, dict(item, at=text.find(item["before"])))
            problems[index] = None if problem is None else problem[1]
    good = [*kept, *(offered[index] for index in standing if problems[index] is None)]
    for index in standing:
        cited = [item for item in findings
                 if item["id"] in offered[index]["evidence"] and item["code"] == "broken_link"]
        if problems[index] is None and any(_still_broken(inventory, good, retirements, removals, item)
                                           for item in cited):
            problems[index] = "the link it repairs still points nowhere in the skill"
    return problems


def _unlinked(inventory, findings, retirements, removals, kept):
    """The engine's content repairs of the broken inline links no kept repair fixed: each link's markup leaves and its
    text stays, where the unit holds that link once."""

    added = []
    for finding in findings:
        if finding["code"] != "broken_link" or not _still_broken(inventory, [*kept, *added], retirements, removals,
                                                                  finding):
            continue
        url = finding["detail"].split(" ", 1)[0]
        text = _unit_text(inventory, finding["unit"])[1]
        pattern = re.compile(r"!?\[([^\]\n]*)\]\(\s*<?" + re.escape(url) + r">?(?:\s+(?:\"[^\"]*\"|'[^']*'))?\s*\)")
        matches = list(pattern.finditer(text))
        if len(matches) != 1:
            continue
        repair = {"unit": finding["unit"], "kind": "content", "before": matches[0].group(0),
                  "after": matches[0].group(1), "parts": None, "reason": UNLINK_REASON, "evidence": [finding["id"]],
                  "at": matches[0].start()}
        if not proposal.unit_edits(inventory, retirements, [*kept, *added, repair], removals)[1]:
            added.append(repair)
    return added


def _label_refusals(inventory, retirements, removals, kept, labels):
    """The code blocks that kept label repairs name and that their language's parser refuses once each unit's kept
    repairs apply, leaving out code its unit held refused with the engine's ``labels`` alone, which the audit's
    findings already name: each with its unit, language, parser, message, content and first line of code."""

    labelled = list(dict.fromkeys(item["unit"] for item in kept if item["kind"] == "label"))
    if not labelled:
        return []
    edits, _found = proposal.unit_edits(inventory, retirements, [*labels, *kept], removals)
    engine_edits, _found = proposal.unit_edits(inventory, retirements, labels, removals)
    found = []
    for uid in labelled:
        text = _unit_text(inventory, uid)[1]
        held = {(item["language"], item["content"])
                for item in model_requests.refused_blocks(render.apply(text, engine_edits.get(uid, [])))}
        repaired = render.apply(text, edits.get(uid, []))
        found += [{"unit": uid, **item} for item in model_requests.refused_blocks(repaired)
                  if (item["language"], item["content"]) not in held]
    return found


def _repair(step):
    inventory, engine = step.read("inventory.json", "inventory"), step.read("engine.json", "engine")
    findings = step.detail["findings"]
    fixed = proposal.fixed(inventory)
    retirements, removals = [*fixed["retirements"], *engine["retirements"]], [*fixed["removals"], *engine["removals"]]
    evidence = {item["id"] for item in service.evidence(step.task.campaign_id)}
    labels = model_requests.engine_repairs(engine)
    kept, previous, refusals, listed, calls = [], [], [], set(), 0
    for _attempt in range(REPAIR_ATTEMPTS):
        request = model_requests.repair(step.folder, step.task.campaign_id, inventory, 1, step.batch, step.detail,
                                        previous, [{key: item[key] for key in REFUSAL_KEYS} for item in refusals])
        answer = step.call("repair", request)
        calls += 1
        offered = [dict(item, parts=None, at=None) for item in answer["repairs"]]
        # The engine's labels stand before the kept repairs, so an offered repair is checked beside both.
        problems = _repair_problems(inventory, findings, evidence, retirements, removals, [*labels, *kept], offered)
        kept += [item for item, problem in zip(offered, problems) if problem is None]
        previous = [{"repair": item, "problem": problem} for item, problem in zip(offered, problems) if problem]
        # Code a label names that its parser refuses is listed once, so its damage is repaired in this round.
        refusals = [item for item in _label_refusals(inventory, retirements, removals, kept, labels)
                    if (item["unit"], item["language"], item["content"]) not in listed]
        listed.update((item["unit"], item["language"], item["content"]) for item in refusals)
        if not previous and not refusals:
            break
    kept += _unlinked(inventory, findings, retirements, removals, [*labels, *kept])
    write_json(within(step.folder, f"repair/{step.task.subject}.json"), seal(
        "repair", inventory_digest=inventory["digest"], round=1, batch=step.batch, findings=findings,
        answer={"repairs": kept}, refused=previous))
    return ({"repairs": len(kept), "refused": len(previous), "refusals": len(listed), "calls": calls},
            _group(("repair",), 1, ["prepare", "round-1/repairs", {}]))


def _repairs_done(step):
    """After round 1's repairs: the engine's splits of units over the line limit, then round 1's decompose batches."""

    inventory, engine = step.read("inventory.json", "inventory"), step.read("engine.json", "engine")
    fixed = proposal.fixed(inventory)
    retirements = [*fixed["retirements"], *engine["retirements"]]
    kept = model_requests.kept_repairs(step.folder, inventory)
    states, found = assembly.states(inventory, retirements, kept, [*fixed["removals"], *engine["removals"]])
    require(not found, "repairs", "kept repairs conflict: " + "; ".join(item["detail"] for item in found[:5]))
    oversized, restructures = assembly.splits(inventory, states, assembly.retired_units(inventory, retirements))
    write_json(step.folder / "engine.json", seal("engine", inventory_digest=inventory["digest"],
                                                 removals=engine["removals"], retirements=engine["retirements"],
                                                 repairs=[*model_requests.engine_repairs(engine), *restructures],
                                                 findings=[*engine["findings"], *oversized]))
    decompose, profile = _decompose_batches(inventory)
    return ({"repairs": len(kept), "oversized": len(oversized), "split": len(restructures),
             "decompose": len(decompose)},
            _queue([["decompose", _subject(1, batch), {"sources": paths, "profile": batch == profile, "findings": []}]
                    for batch, paths in decompose]))


def _decompose(step):
    inventory = step.read("inventory.json", "inventory")
    asked = step.detail["profile"]
    answer = step.call("decompose", model_requests.decompose(step.folder, inventory, step.round, step.batch,
                                                             step.detail))
    require(not asked or answer["profile"] is not None, "model_answer",
            "the batch asked for the profile values gave none")
    counts = {name: len(answer[name]) for name in ("outputs", "areas", "retirements", "titles")}
    write_json(within(step.folder, f"decompose/{step.task.subject}.json"), seal(
        "decompose", inventory_digest=inventory["digest"], round=step.round, batch=step.batch,
        sources=step.detail["sources"], answer=answer if asked else {**answer, "profile": None}))
    return counts, _group(("decompose",), step.round, ["prepare", f"round-{step.round}", {}])


class _Router:
    """Where one round's findings go: the decompose batches whose operations they name, else the batches their path
    belongs to, and the round after's tasks that correct them."""

    def __init__(self, value, origins, profile, decomposed):
        self.origins, self.profile, self.decomposed = origins, profile, decomposed
        self.outputs = {item["path"]: origin for item, origin in zip(value["outputs"], origins["outputs"])}
        self.areas = {}
        for item, origin in zip(value["areas"], origins["areas"]):
            self.areas[item["path"]] = self.areas[item["router"]] = origin
        self.routers = {item["router"] for item in value["areas"]}
        # The batches with a reference file or an area directly in each folder: what its router and catalog list.
        self.listed = {}
        for item, origin in [*zip(value["outputs"], origins["outputs"]), *zip(value["areas"], origins["areas"])]:
            if origin != FIXED and item["summary"] is not None:
                self.listed.setdefault(posixpath.dirname(item["path"]), set()).add(origin)
        self.sources = {path: ("decompose", batch) for batch, artifact in decomposed.items()
                        for path in artifact["sources"]}
        self.routed = {}

    def _operations(self, operations):
        return {origin for origin in (self.origins[name][index] if name in self.origins
                                      else ("decompose", self.profile) for name, index in operations)
                if origin[0] == "decompose"}

    def _places(self, path):
        """The batches a finding on ``path`` goes back to: the batch placing the output there; for a router or catalog
        the engine writes, every batch with a reference file or area directly in its folder, since only those can move
        entries out of a folder over its capacity; the batch declaring the area or router; the batch placing the
        source; else the batch that gave the profile values."""

        if path in self.outputs and self.outputs[path][0] == "decompose":
            return {self.outputs[path]}
        listed = self.listed.get(posixpath.dirname(path))
        if listed and (path in self.routers or catalog_file(posixpath.basename(path))):
            return set(listed)
        if path in self.areas:
            return {self.areas[path]}
        return {self.sources.get(path, ("decompose", self.profile))}

    def finding(self, item):
        correction = {"code": item["code"], "path": item["path"], "detail": item["detail"]}
        for target in self._operations(item.get("operations", [])) or self._places(item["path"]):
            self.routed.setdefault(target, []).append(correction)

    def next_round(self, number):
        """The decompose tasks of round ``number + 1``: every batch with findings."""

        return [["decompose", _subject(number + 1, batch), {
            "sources": self.decomposed[batch]["sources"], "profile": batch == self.profile, "findings": corrections}]
            for (_kind, batch), corrections in sorted(self.routed.items(), key=lambda pair: batch_number(pair[0][1]))]


def _write_staged(folder, files):
    """Replace the staged tree with a candidate's files."""

    fresh = folder / f"{STAGED}.{uuid.uuid4().hex}.tmp"
    fresh.mkdir(parents=True)
    for rel, raw in files.items():
        write_bytes(within(fresh, rel), raw)
    staged, old = folder / STAGED, None
    if staged.exists():
        old = folder / f"{STAGED}.{uuid.uuid4().hex}.old"
        staged.rename(old)
    fresh.rename(staged)
    if old is not None:
        shutil.rmtree(old)


def _staged_files(folder, candidate):
    """The staged bytes of each candidate file, refused when one differs from the candidate."""

    files = {}
    for record in candidate["outputs"]:
        file = within(folder / STAGED, record["path"])
        raw = file.read_bytes() if file.is_file() else None
        if raw is None or sha(raw) != record["sha256"]:
            raise Failure("staged_changed", f"the staged {record['path']} differs from the candidate")
        files[record["path"]] = raw
    return files


def _known(step):
    """What any repair may cite: the audit's and the engine's findings and the evidence items, each with the unit it is
    about or None."""

    known = {item["id"]: item["unit"] for item in step.read("audit.json", "audit")["findings"]}
    known.update({item["id"]: item["unit"] for item in step.read("engine.json", "engine")["findings"]})
    known.update({item["id"]: None for item in service.evidence(step.task.campaign_id)})
    return known


def _layout(step):
    number = step.round
    inventory, engine = step.read("inventory.json", "inventory"), step.read("engine.json", "engine")
    decomposed = latest(step.folder, "decompose", number, inventory)
    repaired = latest(step.folder, "repair", 1, inventory)
    value, origins, profile = assembly.assemble(inventory, number, engine, repaired, decomposed)
    require(profile is not None, "profile_missing", "no decompose batch gave the profile values")
    sealed, found = proposal.validate(inventory, value, review_rounds.cited(_known(step), value))
    for name in ("review.json", "candidate.json"):
        (step.folder / name).unlink(missing_ok=True)
    write_json(step.folder / "proposal.json", sealed)
    router = _Router(value, origins, profile, decomposed)
    result = {"round": number, "proposal_findings": len(found), "assembled_retirements": len(value["retirements"]),
              "assembled_outputs": len(value["outputs"]),
              "model_outputs": sum(len(item["answer"]["outputs"]) for item in decomposed.values()),
              "automatic_outputs": len(proposal.fixed(inventory)["outputs"]),
              "model_retirements": sum(len(item["answer"]["retirements"]) for item in decomposed.values()),
              "automatic_retirements": len(proposal.fixed(inventory)["retirements"]) + len(engine["retirements"])}
    if found:
        if (step.folder / STAGED).exists():
            shutil.rmtree(step.folder / STAGED)
        write_json(step.folder / "verification.json", seal(
            "verification", inventory_digest=inventory["digest"], proposal_digest=sealed["digest"],
            candidate_digest=None, condition="structural_failure",
            findings=[{key: item[key] for key in ("code", "path", "detail")} for item in found], metrics={},
            required_reviews=[]))
        for item in found:
            router.finding(item)
        return result, _staging() if number >= MAX_LAYOUT_ROUNDS else _queue(router.next_round(number))
    candidate, files = render.build(inventory, sealed)
    _write_staged(step.folder, files)
    write_json(step.folder / "candidate.json", candidate)
    verification = verification_check.verify(inventory, sealed, candidate, files)
    write_json(step.folder / "verification.json", verification)
    faults = [item for item in verification["findings"] if item["code"] in FAULT_CODES or item["path"] in FAULT_PATHS]
    require(not faults, "verification", f"{len(faults)} findings no correction round fixes: " + "; ".join(
        f"{item['code']} {item['path']}: {item['detail']}" for item in faults[:5]))
    result.update(condition=verification["condition"], findings=len(verification["findings"]),
                  outputs=len(candidate["outputs"]), reviews=len(verification["required_reviews"]))
    if verification["condition"] == "structural_failure":
        for item in verification["findings"]:
            router.finding(item)
        return result, _staging() if number >= MAX_LAYOUT_ROUNDS else _queue(router.next_round(number))
    return result, _review_round(step, inventory, sealed, candidate, verification, number, {})


def _review_round(step, inventory, value, candidate, verification, number, carried):
    """The follow-up of a verified candidate of round ``number``: its review batches of the items not carried over,
    or, when every item carries over, its review recorded and the stage step."""

    required = verification["required_reviews"]
    kept = within(step.folder, f"review/{_subject(number, 'carried.json')}")
    kept.unlink(missing_ok=True)
    held = [item for item in required if item["id"] in carried]
    if held:
        write_json(kept, seal("review_batch", candidate_digest=candidate["digest"], round=number, batch="carried",
                              items=held, answer={"decisions": [carried[item["id"]] for item in held]},
                              facts={item["id"]: review.basis(value, item) for item in held}, refused=[]))
    pending = [item for item in required if item["id"] not in carried]
    if not pending:
        write_json(step.folder / "review.json", review.record(
            verification, [review_rounds.decision(carried[item["id"]]) for item in held], number))
        return _staging()
    return _queue([["review", _subject(number, f"batch-{index:02d}"), {"items": ids}]
                   for index, ids in enumerate(review_rounds.batches(inventory, candidate, pending), start=1)])


def _review(step):
    number = step.round
    inventory, value = step.read("inventory.json", "inventory"), step.read("proposal.json", "proposal")
    candidate, verification = step.read("candidate.json", "candidate"), step.read("verification.json", "verification")
    engine = step.read("engine.json", "engine")
    require(verification["candidate_digest"] == candidate["digest"] and candidate["proposal_digest"] == value["digest"]
            and value["round"] == number, "stale", f"{step.task.subject} reviews a candidate that is not the latest")
    wanted = step.detail["items"]
    items = [item for item in verification["required_reviews"] if item["id"] in set(wanted)]
    require(len(items) == len(wanted), "review_items", "the batch names items its verification does not hold")
    files = _staged_files(step.folder, candidate)
    facts = model_requests.contexts(inventory, value, candidate, files, items, engine)
    previous = review_rounds.previous(step.folder, number, set(wanted))
    checker = fixes.Facts(inventory, value, candidate, files)
    base = {key: value[key] for key in ("round", "outputs", "areas", "repairs", "retirements", "removals", "profile")}
    restorable, known = review_rounds.restorations(step.folder, inventory, engine), _known(step)
    asked, decided, refused, calls = items, {}, [], 0
    for _attempt in range(REVIEW_ATTEMPTS):
        request = {**model_requests.review_request(number, step.batch, inventory, value, candidate, asked, facts,
                                                   previous), "refused": refused}
        try:
            answer = step.call("review", request)
        except _TimedOut:
            if len(wanted) < 2:
                raise
            half = (len(wanted) + 1) // 2
            parts = [wanted[:half], wanted[half:]]
            return ({"timed_out": True, "split": [len(part) for part in parts], "calls": calls + 1},
                    _queue([["review", _subject(number, f"{step.batch}-{index}"), {"items": part}]
                            for index, part in enumerate(parts, start=1)]))
        calls += 1
        ids = [decision["id"] for decision in answer["decisions"]]
        require(sorted(ids) == sorted(item["id"] for item in asked) and len(set(ids)) == len(ids), "model_answer",
                "the decisions are not exactly one for each item")
        by_id, refused = {item["id"]: item for item in asked}, []
        for decision in answer["decisions"]:
            kept, changes = [], []
            for fix in decision["fixes"]:
                if decision["result"] == "accepted":
                    refused.append({"id": decision["id"], "fix": fix,
                                    "reason": "an accepted item takes no fixes; reject it to give them"})
                    continue
                try:
                    change = fixes.check(checker, by_id[decision["id"]], fix, changes)
                    review_rounds.with_earlier(inventory, base, restorable, known, number, [*changes, change])
                    changes.append(change)
                    kept.append(fix)
                except Failure as exc:
                    refused.append({"id": decision["id"], "fix": fix, "reason": str(exc.detail)[:1000]})
            decided[decision["id"]] = dict(decision, fixes=kept, changes=changes)
        retry = {item["id"] for item in refused}
        if not retry:
            break
        asked = [item for item in items if item["id"] in retry]
    write_json(within(step.folder, f"review/{step.task.subject}.json"), seal(
        "review_batch", candidate_digest=candidate["digest"], round=number, batch=step.batch, items=items,
        answer={"decisions": [decided[item["id"]] for item in items]},
        facts={item["id"]: review.basis(value, item) for item in items}, refused=refused))
    rejected = sum(decision["result"] == "rejected" for decision in decided.values())
    return ({"decisions": len(decided), "rejected": rejected, "refused": len(refused), "calls": calls},
            _group(("review",), number, ["prepare", f"round-{number}/review", {}]))


def _record(step):
    """Record one round's review, then stage, or apply its fixes and verify round ``N + 1`` for its review."""

    number = step.round
    inventory, value = step.read("inventory.json", "inventory"), step.read("proposal.json", "proposal")
    candidate, verification = step.read("candidate.json", "candidate"), step.read("verification.json", "verification")
    decisions, bases = [], {}
    for file in review_rounds.round_files(step.folder, number):
        artifact = checked(load_json(file), "review_batch")
        require(artifact["candidate_digest"] == verification["candidate_digest"], "stale",
                f"{file.name} reviews another candidate")
        decisions += artifact["answer"]["decisions"]
        bases.update(artifact["facts"])
    reviewed = review.record(verification, [review_rounds.decision(item) for item in decisions], number)
    write_json(step.folder / "review.json", reviewed)
    rejected = [item for item in decisions if item["result"] == "rejected"]
    rounds = len({path.parent.name for path in (step.folder / "review").glob("round-*/batch-*.json")
                  if int(path.parent.name.split("-")[1]) <= number})
    result = {"round": number, "condition": reviewed["condition"], "decisions": len(decisions),
              "rejected": len(rejected), "review_rounds": rounds}
    if not rejected or rounds >= MAX_REVIEW_ROUNDS:
        return result, _staging()
    order = {item["id"]: index for index, item in enumerate(verification["required_reviews"])}
    staged, counter = [], 0
    for decision in sorted(rejected, key=lambda item: order[item["id"]]):
        changes = []
        for change in decision.get("changes", []):
            if change["op"] == "repair" and change["repair"] is not None:
                counter += 1
                change = dict(change, repair=dict(change["repair"], evidence=[f"x{number}-{counter}"]))
            changes.append(change)
        staged.append((decision["id"], decision.get("fixes", []), changes))
    # Every change names the paths the reviewer read, so the items renaming an area folder apply after the others,
    # the deepest area first.
    def late(entry):
        depths = [change["area"].count("/") for change in entry[2] if change["op"] == "folder"]
        return (1, -max(depths)) if depths else (0, 0)

    staged.sort(key=late)
    restorable = review_rounds.restorations(step.folder, inventory, step.read("engine.json", "engine"))
    sealed, fresh, files, checked_again, outcomes = review_rounds.settle(inventory, value, staged, number,
                                                                         restorable, _known(step))
    write_json(within(step.folder, f"review/round-{number}/fixes.json"), seal(
        "review_fixes", candidate_digest=candidate["digest"], round=number, items=outcomes))
    write_json(step.folder / "proposal.json", sealed)
    _write_staged(step.folder, files)
    write_json(step.folder / "candidate.json", fresh)
    write_json(step.folder / "verification.json", checked_again)
    (step.folder / "review.json").unlink(missing_ok=True)
    accepted = {item["id"]: item for item in decisions if item["result"] == "accepted"}
    carried = {item["id"]: review_rounds.decision(accepted[item["id"]]) for item in checked_again["required_reviews"]
               if item["id"] in accepted and bases.get(item["id"]) == review.basis(sealed, item)}
    result.update(applied=sum(entry["outcome"] == "applied" for items in outcomes.values() for entry in items),
                  refused=sum(entry["outcome"] == "refused" for items in outcomes.values() for entry in items),
                  carried=len(carried))
    return result, _review_round(step, inventory, sealed, fresh, checked_again, number + 1, carried)


def _prepare(step):
    if step.batch == "repairs":
        return _repairs_done(step)
    if step.batch == "review":
        return _record(step)
    return _layout(step)


def _stage(step):
    """Verify the staged candidate once more and move the campaign to ``review``, where the owner decides."""

    inventory, value = step.read("inventory.json", "inventory"), step.read("proposal.json", "proposal")
    verification = step.read("verification.json", "verification")
    if (step.folder / "candidate.json").is_file():
        candidate, staged = step.read("candidate.json", "candidate"), step.folder / STAGED
        files = ({rel: within(staged, rel).read_bytes() for rel in inventories.walk(staged)[0]}
                 if staged.is_dir() else {})
        final = verification_check.verify(inventory, value, candidate, files)
        if final["digest"] != verification["digest"]:
            write_json(step.folder / "verification.json", final)
        verification = final
    reviewed = step.folder / "review.json"
    return ({"condition": verification["condition"],
             "review": checked(load_json(reviewed), "review")["condition"] if reviewed.is_file() else None},
            _queue([], "review"))


STEPS = {"audit": _audit, "decompose": _decompose, "repair": _repair, "prepare": _prepare, "review": _review,
         "stage": _stage}


def run(task, holder, caller=None, *, path=None):
    """Run one claimed conformance step and record its outcome, which it returns.

    ``task`` is the claimed task, ``holder`` the worker holding it and ``caller`` the controller's ``ModelCaller``,
    which the decompose, repair and review steps need. The step finishes with the tasks that follow it; an answer that
    breaks its contract adds a verdict; a model call its provider or environment stopped, or a file system error,
    releases the task as an environment failure, and a cancellation releases it cleanly; any other refusal sets it
    aside at once. A campaign database failure is the caller's.
    """

    from ..database import tasks
    from ..database.connection import DatabaseError

    require(task.kind in STEPS, "step", f"{task.kind} is no conformance step")
    outcome = {"task_id": task.task_id, "kind": task.kind, "subject": task.subject}
    try:
        identity.assert_current()
        step = _Step(task, caller, path)
        if task.kind == "audit" and step.detail.get("current_engine"):
            from .current_state import prepare
            result, follow = prepare(step)
        else:
            result, follow = STEPS[task.kind](step)
        identity.assert_current()
    except DatabaseError:
        raise
    except Failure as exc:
        problem = {"code": exc.code, "detail": str(exc.detail)[:2000]}
        if exc.code in ("cancelled", "provider_cleanup", "engine_changed"):
            tasks.release(task.task_id, holder, environment=exc.code == "provider_cleanup",
                          reason=problem["detail"][:512],
                          path=path)
            return {**outcome, "outcome": "released", **problem}
        if exc.code == "model_answer":
            changed = tasks.reject(task.task_id, holder, problem, path=path)
            return {**outcome, "outcome": "rejected" if changed.state == "ready" else "set_aside", **problem}
        tasks.set_aside(task.task_id, holder, problem, path=path)
        return {**outcome, "outcome": "set_aside", **problem}
    except (_Interrupted, OSError) as exc:
        code = "provider_unavailable" if isinstance(exc, _Interrupted) and not isinstance(exc, _TimedOut) \
            else "environment"
        problem = {"code": code, "detail": shown_error(exc)[:2000]}
        tasks.release(task.task_id, holder, environment=True, reason=problem["detail"][:512], path=path)
        return {**outcome, "outcome": "released", **problem}
    except Exception as exc:  # noqa: BLE001 - a step's own defect sets its task aside instead of stopping the worker
        problem = {"code": "error", "detail": f"{type(exc).__name__}: {shown_error(exc)}"[:2000]}
        tasks.set_aside(task.task_id, holder, problem, path=path)
        return {**outcome, "outcome": "set_aside", **problem}
    tasks.finish(task.task_id, holder, result, follow=follow, path=path)
    return {**outcome, "outcome": "done", "result": result}
