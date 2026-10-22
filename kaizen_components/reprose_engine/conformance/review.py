"""Review: the decisions a reviewer makes on what verification cannot prove, bound to one verified candidate.

Verification proves structure: every output byte traced to its source or a declared operation, every link resolving,
every rule met. It cannot prove meaning, so a reviewer reads each item against the whole source pages it comes from
and accepts it or rejects it with the fixes that would make it right, which the engine checks and applies:

- ``profile``: the skill's trigger description, metadata, dates, documentation URL and translations, and ``root`` for
  each separate product root the proposal declares, with its own values.
- ``area``: each declared area, whose folder name is a subject and whose topic and "Open when" summary fit it.
- ``path``: each English Markdown output, whose path alone, read with its folders, says what it holds, and which
  holds one complete subject that relies on no "see above" it no longer holds. Its decision covers everything that
  made it: the lines removed from it, the repairs in it, any code in it its parser refused, and the retirements of its
  source pages it hosts, each a retired unit whose nearest placed neighbour of the same page it holds.
- ``retirement``: each source file none of whose units is placed and that a decompose answer or the engine retired,
  in part or whole.

The operations the inventory's roles decide (``proposal.fixed``) are not judged, so they get no item and no host.
Each item names the operations behind it, and the digest of their values (``basis``) is what a decision is made on:
an accepted decision carries over to a later round while that digest stays the same, so a link another file's move
rewrote changes nothing. A review records one decision per item of its verification and accepts the candidate only
when every decision accepts; deployment still waits for the owner's approval.
"""

from . import proposal as operations
from .contracts import canonical, checked, fields, require, seal, sha
from .render import reference

REVIEWER = (3, 200)
EVIDENCE = (32, 1000)
RESULTS = ("accepted", "rejected")


def _item(identifier, kind, path, operation_list):
    return {"id": identifier, "kind": kind, "path": path, "operations": operation_list}


def _translation(path, roots, tags):
    """Whether an output sits in a skill root's translation folder, ``references/<tag>/``."""

    for root in roots:
        prefix = f"{root}/references/" if root else "references/"
        if path.startswith(prefix):
            head, _, rest = path[len(prefix):].partition("/")
            if rest and head in tags:
                return True
    return False


def retired(inventory, proposal):
    """Each unit a retirement that is not fixed takes, by unit ID, with the retirement's index."""

    fixed = operations.fixed(inventory)["retirements"]
    by_path = {source["path"]: source for source in inventory["sources"]}
    found = {}
    for index, item in enumerate(proposal["retirements"]):
        if item in fixed:
            continue
        source = by_path.get(item["target"])
        for uid in [unit["id"] for unit in source["units"]] if source else [item["target"]]:
            found.setdefault(uid, index)
    return found


def hosts(inventory, proposal):
    """The item that judges each retirement that is not fixed: ``path:<output>`` for a unit whose page has a placed
    unit, the English output holding its nearest placed neighbour, the one before it first; else
    ``retirement:<page>``."""

    profile = proposal["profile"]
    roots = ["", *(item["path"] for item in profile["product_roots"])]
    tags = {item["tag"] for item in profile["translations"]}
    homes = {}
    for output in proposal["outputs"]:
        if not output["path"].endswith(".md") or _translation(output["path"], roots, tags):
            continue
        for ref in output["units"]:
            homes.setdefault(reference(ref)[0], []).append(output["path"])
    gone, found = retired(inventory, proposal), {}
    for source in inventory["sources"]:
        ids = [unit["id"] for unit in source["units"]]
        for position, uid in enumerate(ids):
            if uid not in gone:
                continue
            before = [homes[other][-1] for other in reversed(ids[:position]) if other in homes]
            after = [homes[other][0] for other in ids[position + 1:] if other in homes]
            host = (before or after or [None])[0]
            found[uid] = f"path:{host}" if host else f"retirement:{source['path']}"
    return found


def required(inventory, proposal, records):
    """The review items of a candidate's output records, each ``{id, kind, path, operations}``, in a stable order."""

    profile = proposal["profile"]
    roots = ["", *(item["path"] for item in profile["product_roots"])]
    tags = {item["tag"] for item in profile["translations"]}
    positions = {item["path"]: index for index, item in enumerate(proposal["outputs"])}
    gone, hosted = retired(inventory, proposal), hosts(inventory, proposal)
    edits = {}
    for name in ("removals", "repairs"):
        for index, item in enumerate(proposal[name]):
            edits.setdefault(item["unit"], []).append([name, index])
    items = [_item("profile", "profile", "SKILL.md", [])]
    items += [_item(f"root:{item['path']}", "root", f"{item['path']}/SKILL.md", [])
              for item in profile["product_roots"]]
    items += [_item(f"area:{item['path']}", "area", item["path"], [["areas", index]])
              for index, item in enumerate(proposal["areas"])]
    for record in sorted(records, key=lambda value: value["path"]):
        if record["role"] != "markdown" or _translation(record["path"], roots, tags):
            continue
        index = positions[record["path"]]
        units = list(dict.fromkeys(reference(ref)[0] for ref in proposal["outputs"][index]["units"]))
        listed = [["outputs", index], *(operation for uid in units for operation in edits.get(uid, []))]
        listed += [["retirements", gone[uid]] for uid, host in hosted.items() if host == f"path:{record['path']}"]
        items.append(_item(f"path:{record['path']}", "path", record["path"], _unique(listed)))
    pages = {}
    for uid, host in hosted.items():
        if host.startswith("retirement:"):
            pages.setdefault(host, []).append(["retirements", gone[uid]])
    items += [_item(host, "retirement", host.split(":", 1)[1], _unique(listed))
              for host, listed in sorted(pages.items())]
    return items


def _unique(listed):
    return [list(pair) for pair in dict.fromkeys(tuple(pair) for pair in listed)]


def basis(proposal, item):
    """The digest of the operation values one item's decision is made on."""

    values = [proposal[name][index] for name, index in item["operations"]]
    if item["kind"] == "profile":
        values = [{key: proposal["profile"][key] for key in operations.PROFILE if key != "product_roots"}]
    elif item["kind"] == "root":
        values = [root for root in proposal["profile"]["product_roots"] if f"root:{root['path']}" == item["id"]]
    return sha(canonical({"kind": item["kind"], "path": item["path"], "values": values}))


def _text(value, bounds):
    return isinstance(value, str) and bounds[0] <= len(value.strip()) and len(value) <= bounds[1]


def record(verification, decisions, round_number):
    """The sealed review of one round: exactly one decision for each item of the verification, each ``{id,
    reviewer, result, evidence}`` with ``result`` accepted or rejected, kept in the items' order."""

    checked(verification, "verification")
    require(verification["condition"] in ("verified", "review_required"), "review_blocked",
            "A verification with findings is corrected, not reviewed")
    require(type(round_number) is int and round_number >= 1, "review_contract", "round is a positive integer")
    require(isinstance(decisions, list), "review_contract", "decisions is a list")
    order = {item["id"]: index for index, item in enumerate(verification["required_reviews"])}
    seen = set()
    for decision in decisions:
        fields(decision, ("id", "reviewer", "result", "evidence"))
        require(decision["id"] in order and decision["id"] not in seen, "review_id", str(decision["id"]))
        require(decision["result"] in RESULTS, "review_result", decision["id"])
        require(_text(decision["reviewer"], REVIEWER), "review_reviewer", decision["id"])
        require(_text(decision["evidence"], EVIDENCE), "review_evidence", decision["id"])
        seen.add(decision["id"])
    require(seen == set(order), "review_incomplete", ", ".join(sorted(set(order) - seen)))
    ordered = sorted(decisions, key=lambda decision: order[decision["id"]])
    return seal("review", verification_digest=verification["digest"], candidate_digest=verification["candidate_digest"],
                round=round_number, decisions=ordered,
                condition="verified" if all(item["result"] == "accepted" for item in ordered) else "review_required")


def accepted(verification, review):
    """Refuses unless the review binds this verification, is the one ``record`` makes, and accepts every item."""

    checked(verification, "verification")
    checked(review, "review")
    require(review["verification_digest"] == verification["digest"]
            and review["candidate_digest"] == verification["candidate_digest"], "stale",
            "The review does not bind these exact bytes")
    require(review["condition"] == "verified", "review_required", "Every required decision must be accepted")
    require(record(verification, review["decisions"], review["round"]) == review, "review_mismatch",
            "Invalid review artifact")
