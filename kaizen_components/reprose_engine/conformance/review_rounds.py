"""Review rounds: the parts of a review round that need no step of their own, which ``pipeline``'s steps call.

- ``batches`` groups a verified candidate's review items for the review tasks: the profile, root and area items, then
  each set of items whose source pages share files, within ``model_contract.REVIEW_ITEMS`` items and
  ``model_contract.REVIEW_BYTES`` bytes of files and pages, so one call answers a batch within the call time limit.
- ``decision``, ``round_files`` and ``previous`` read a round's recorded decisions and what became of earlier fixes.
- ``with_earlier`` tries one fix's change with its item's earlier changes against the proposal in the review task, so
  a fix that conflicts with them is refused where it was given.
- ``settle`` applies a round's kept fixes item by item in the record step, adds the engine's title removals to each
  output a fix creates or renames (``titled``), and reverts the items a proposal or verification finding blames
  (``touched``), each with that finding, until the candidate verifies.
- ``cited`` and ``publish`` give the evidence a proposal's repairs may cite, and render, stage and verify a proposal
  value, for the layout rounds and the record step alike.
"""

import copy
import posixpath

from . import assembly, fixes, model_contract, model_requests, proposal, render
from . import verify as verification_check
from .contracts import Failure, checked, load_json, require
from .model_requests import batch_number

# The review items about the skill's profile, its product roots and its areas, which batch together first.
PROFILE_KINDS = ("profile", "root", "area")


def cited(known, value):
    """What a proposal's repairs may cite: what any repair may cite and the review fixes behind its repairs."""

    return {**known, **{key: item["unit"] for item in value["repairs"] for key in item["evidence"]
                        if verification_check.REVIEW_FIX.fullmatch(key)}}


def publish(inventory, value, known):
    """Render, stage and verify a proposal value with no findings; the sealed proposal, candidate and verification."""

    sealed, found = proposal.validate(inventory, value, cited(known, value))
    require(not found, "proposal", "; ".join(f"{item['code']} {item['path']}: {item['detail']}" for item in found[:5]))
    candidate, files = render.build(inventory, sealed)
    verification = verification_check.verify(inventory, sealed, candidate, files)
    return sealed, candidate, files, verification


def batches(inventory, candidate, items):
    """Batches of review items within ``model_contract.REVIEW_ITEMS`` items and ``model_contract.REVIEW_BYTES`` bytes of
    files and pages: the profile, root and area items, then each set of items whose source pages share files, in order,
    a set starting a new batch when it does not fit the current one, so it shares a batch whole unless it alone is too
    big."""

    records = {record["path"]: record for record in candidate["outputs"]}
    sizes = {source["path"]: source["size"] for source in inventory["sources"]}
    pages, parent = {}, {}

    def root(key):
        while parent.setdefault(key, key) != key:
            key = parent[key]
        return key

    for item in items:
        if item["kind"] in {"profile", "root"}:
            name = item["id"].split(":", 1)[-1] if item["kind"] == "root" else ""
            pages[item["id"]] = model_requests.profile_sources(inventory, name)
        elif item["kind"] == "path":
            pages[item["id"]] = sorted({piece["source"] for piece in records[item["path"]]["segments"]
                                        if piece["role"] in render.PLACED})
        elif item["kind"] == "retirement":
            pages[item["id"]] = [item["path"]]
        for page in pages.get(item["id"], []):
            parent[root(f"page:{page}")] = root(item["id"])
    groups = {}
    for item in items:
        key = "profile" if item["kind"] in PROFILE_KINDS else root(item["id"])
        groups.setdefault(key, []).append(item)
    def weight(members, held):
        own = {page for item in members for page in pages.get(item["id"], []) if page not in held}
        return sum(records[item["path"]]["size"] for item in members if item["path"] in records) + sum(
            sizes.get(page, 0) for page in own)

    found, current, held, size = [], [], set(), 0
    for members in groups.values():
        if current and (len(current) + len(members) > model_contract.REVIEW_ITEMS
                        or size + weight(members, held) > model_contract.REVIEW_BYTES):
            found.append(current)
            current, held, size = [], set(), 0
        for item in members:
            added = weight([item], held)
            if current and (len(current) >= model_contract.REVIEW_ITEMS or size + added > model_contract.REVIEW_BYTES):
                found.append(current)
                current, held, size = [], set(), 0
                added = weight([item], held)
            current.append(item["id"])
            held.update(pages.get(item["id"], []))
            size += added
    if current:
        found.append(current)
    return found


def decision(answer):
    """One review decision as the review record holds it."""

    return {key: answer[key] for key in ("id", "reviewer", "result", "evidence")}


def round_files(folder, number):
    """The review batch artifacts of one round, the carried decisions last."""

    base = folder / "review" / f"round-{number}"
    files = sorted(base.glob("batch-*.json"), key=lambda found: batch_number(found.stem)) if base.is_dir() else []
    return files + ([base / "carried.json"] if (base / "carried.json").is_file() else [])


def previous(folder, number, wanted):
    """Each wanted item's latest decision before round ``number``, with what became of its fixes, by item ID."""

    found = {}
    for earlier in range(number - 1, 0, -1):
        outcomes = folder / "review" / f"round-{earlier}" / "fixes.json"
        applied = checked(load_json(outcomes), "review_fixes")["items"] if outcomes.is_file() else {}
        for file in round_files(folder, earlier):
            artifact = checked(load_json(file), "review_batch")
            for answer in artifact["answer"]["decisions"]:
                if answer["id"] in wanted and answer["id"] not in found:
                    found[answer["id"]] = {
                        "round": earlier, "result": answer["result"], "evidence": answer["evidence"],
                        "fixes": applied.get(answer["id"], []),
                        "refused": [item for item in artifact["refused"] if item["id"] == answer["id"]]}
    return found


def titled(inventory, before, value):
    """A proposal value with the engine's title removals (``assembly.titles``) of each output a review fix created or
    renamed, such as a split's new file beginning with the heading its filename repeats."""

    old = {item["path"] for item in before["outputs"]}
    fresh = [item for item in value["outputs"] if item["path"] not in old]
    if not fresh:
        return value
    return dict(value, removals=[*value["removals"], *assembly.titles(inventory, dict(value, outputs=fresh), set())])


def with_earlier(inventory, value, restorable, known, number, changes):
    """Refuse the last of one item's changes when, made after the item's earlier ones, it brings a proposal finding,
    such as an edit overlapping one of them, so the reviewer corrects it in the review task. Each repair cites a
    review fix ID of this round, as the record step numbers them."""

    numbered = [dict(change, repair=dict(change["repair"], evidence=[f"x{number}-{index}"]))
                if change["op"] == "repair" and change["repair"] is not None else change
                for index, change in enumerate(changes, start=1)]
    trial = fixes.apply(inventory, value, numbered, restorable)
    found = proposal.validate(inventory, trial, cited(known, trial))[1]
    if found:
        raise Failure("fix", f"made after this item's earlier fixes, it brings {found[0]['code']} {found[0]['path']}: "
                             f"{found[0]['detail']}")


def restorations(folder, inventory, engine):
    """The engine's removals and round 1's repairs of each unit, the engine's labels among them, which a unit placed
    again takes back."""

    found = {}
    for item in [*proposal.fixed(inventory)["removals"], *engine["removals"]]:
        found.setdefault(item["unit"], {"removals": [], "repairs": []})["removals"].append(item)
    for item in model_requests.kept_repairs(folder, inventory):
        found.setdefault(item["unit"], {"removals": [], "repairs": []})["repairs"].append(item)
    return found


def touched(value, changes):
    """The paths one item's changes touch and their folders: a verification finding on one of the paths blames the
    item, and so does one on a file the engine writes in one of the folders, a router, catalog or entrypoint."""

    homes = {render.reference(ref)[0]: item["path"] for item in value["outputs"] for ref in item["units"]}
    paths = set()
    for change in changes:
        if change["op"] in ("repair", "removal"):
            unit = (change.get("repair") or change.get("replaces") or change.get("removal") or {})["unit"]
            if unit in homes:
                paths.add(homes[unit])
        paths.update(change.get(key) for key in ("output", "path", "area", "to", "page") if change.get(key))
        if change["op"] in ("profile", "root"):
            paths.add(f"{change['root']}/SKILL.md" if change.get("root") else "SKILL.md")
    folders = {posixpath.dirname(path) for path in paths} | paths
    return paths, folders


def settle(inventory, value, staged, number, restorable, known):
    """Apply each item's changes in order, refusing an item whose changes bring a proposal finding, then render and
    verify, reverting the items a verification finding blames until the candidate verifies. Returns the sealed
    proposal, candidate, files and verification of round ``number + 1`` and each item's fix outcomes.

    ``staged`` holds each rejected item's ID, kept fixes and changes, in the order they apply; ``restorable`` and
    ``known`` are as ``restorations`` and the steps' evidence give them."""

    base = {key: copy.deepcopy(value[key]) for key in ("outputs", "areas", "repairs", "retirements", "removals",
                                                         "profile")}
    base["round"] = number + 1
    outcomes = {}

    def refused(kept, finding):
        detail = f"{finding['code']} {finding['path']}: {finding['detail']}"[:1000]
        return [{"fix": fix, "outcome": "refused", "detail": detail} for fix in kept]

    def build(allowed):
        """The allowed items' changes applied in order, each item kept only when the proposal stays without
        findings, and the items kept."""

        current, applied = base, []
        for item_id, kept, changes in staged:
            if item_id not in allowed or not changes:
                continue
            try:
                trial = titled(inventory, current, fixes.apply(inventory, current, changes, restorable))
                found = proposal.validate(inventory, trial, cited(known, trial))[1]
            except Failure as exc:
                trial, found = None, [{"code": exc.code, "path": "", "detail": str(exc.detail)}]
            if trial is None or found:
                outcomes[item_id] = refused(kept, found[0])
                continue
            current, applied = trial, [*applied, item_id]
        return current, applied

    current, applied = build({item_id for item_id, _kept, _changes in staged})
    while True:
        sealed, candidate, files, verification = publish(inventory, current, known)
        if not verification["findings"]:
            break
        # Each item a finding blames, with the first finding that blames it, which the next round's reviewer reads.
        blamed, placed = {}, {item["path"] for item in current["outputs"]}
        for item_id, _kept, changes in staged:
            paths, folders = touched(current, changes) if item_id in applied else (set(), set())
            finding = next((item for item in verification["findings"] if item["path"] in paths or (
                item["path"] not in placed and posixpath.dirname(item["path"]) in folders)), None)
            if finding is not None:
                blamed[item_id] = finding
        blamed = blamed or {item_id: verification["findings"][0] for item_id in applied}
        require(blamed, "verification", "the reviewed candidate no longer verifies: " + "; ".join(
            f"{item['code']} {item['path']}: {item['detail']}" for item in verification["findings"][:5]))
        for item_id, kept, _changes in staged:
            if item_id in blamed:
                outcomes[item_id] = refused(kept, blamed[item_id])
        current, applied = build(set(applied) - set(blamed))
    for item_id, kept, _changes in staged:
        if item_id in applied:
            outcomes[item_id] = [{"fix": fix, "outcome": "applied", "detail": ""} for fix in kept]
    return sealed, candidate, files, verification, outcomes
