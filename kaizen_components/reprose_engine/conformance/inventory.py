"""Inventory: the conformance snapshot of a campaign's whole source root.

Every shard of a campaign shares its one source root, so the inventory walks that root once, in sorted path order,
leaving out version-control metadata (``.git``, ``.hg``, ``.svn``) and the root's subject marker
(``reprose-subject.json``, which tells campaigns what the tree is and never deploys), refusing linked paths and
special files, within a 256 MiB bound. It records the campaign's skill, the name the skill profile gives the
entrypoint. A Markdown file whose author task is done is read from its authored working bytes, which must
hash to the task's completion record, and names that task; every other file is read as the source holds it.

Each file records its role, bytes, hash, size and physical lines. Markdown files, the entrypoint included, also
record their blocks and units, with each code block's normalized language, syntax class and the parser that decided
the class. Once every file is read, a fence with no label takes the language a reader would take it to be in, with the
evidence that gives it (``code_language.infer``), and is classified in that language; its ``label`` stays empty, as the
source holds it. Any other file is one ``file`` unit holding its whole bytes, so moving it is an output too. Unit IDs
run across the inventory in walk order (``u1``, ``u2``, ...), the parts of an oversized unit add their number
(``u12.1``, ...), and the inventory digest binds them all.

The main root and each separate product root, a top-level folder holding its own ``SKILL.md`` such as one product
of a product family, give the same roles: ``entrypoint`` (its ``SKILL.md``), ``readme`` (its ``README.md``, the public
package page, kept whole) and ``template`` (any file under one of the skill profile's template folders, ``assets/``,
``scripts/`` and ``evals/``). ``references`` and the template folders are never product roots, so a package nested in
a reference tree stays a naming finding. Anywhere, a name gives ``license`` (the content templates' license names,
``LICENSE*``, ``NOTICE*`` and ``COPYING*``), ``catalog`` (the profile's catalog name, ``topics.json``, and its
focused form, ``topics-*.json``) or ``artifact`` (retrieval corpora: ``.jsonl`` and ``.ndjson``); other ``.md`` files
are ``markdown`` and every other file a ``resource``.
"""

import functools
import os
import posixpath
import re
from pathlib import Path

from ..discovery_roots import SUBJECT_MARKER
from . import code_language, code_syntax, defects, markdown, reprose, skill_profile, templates, units
from .contracts import Failure, checked, decode, encode, lines, policy, require, seal, sha
from .paths import located, no_links, relative, stored, within

LIMIT = 256 * 1024 * 1024
VERSION_CONTROL = (".git", ".hg", ".svn")
ARTIFACTS = (".jsonl", ".ndjson")
PARSED = ("entrypoint", "markdown")


@functools.lru_cache(maxsize=1)
def _catalog_name():
    stem, suffix = posixpath.splitext(skill_profile.catalog_name())
    return re.compile(re.escape(stem) + r"(?:-[^/]+)?" + re.escape(suffix))


def catalog_file(name):
    """Whether a file name is a topic catalog's: the profile's catalog name, or its stem, a hyphen, a focus and its
    suffix, as ``topics-guides.json``."""

    return _catalog_name().fullmatch(name) is not None


def product_roots(paths):
    """The separate product roots among source paths: top-level folders holding their own ``SKILL.md``."""

    return sorted({rel.split("/")[0] for rel in paths if rel.count("/") == 1 and rel.endswith("/SKILL.md")
                   and rel.split("/")[0] not in ("references", *skill_profile.template_folders())})


def role(rel, roots=()):
    """The role of one file, by its path below the source root and the product roots."""

    parts = rel.split("/")
    local = parts[1:] if len(parts) > 1 and parts[0] in roots else parts
    name = parts[-1]
    if local == ["SKILL.md"]:
        return "entrypoint"
    if local == ["README.md"]:
        return "readme"
    if len(local) > 1 and local[0] in skill_profile.template_folders():
        return "template"
    if templates.pattern("common.file_names.license").fullmatch(name):
        return "license"
    if catalog_file(name):
        return "catalog"
    if name.lower().endswith(ARTIFACTS):
        return "artifact"
    if name.lower().endswith(".md"):
        return "markdown"
    return "resource"


def walk(root):
    """Every file below a root as a relative POSIX path in sorted order, and what is left out: the version-control
    folders and the root's subject marker. A linked path or special file refuses. The deploy plan reads a target root
    the same way."""

    found, excluded, pending = [], [], [root]
    while pending:
        folder = pending.pop()
        with os.scandir(folder) as entries:
            for entry in entries:
                path = Path(entry.path)
                rel = path.relative_to(root).as_posix()
                linked = entry.is_symlink() or (hasattr(path, "is_junction") and path.is_junction())
                require(not linked, "linked_path", rel)
                if entry.is_dir(follow_symlinks=False):
                    if entry.name in VERSION_CONTROL:
                        excluded.append(rel)
                    else:
                        pending.append(path)
                elif entry.is_file(follow_symlinks=False):
                    (excluded if rel == SUBJECT_MARKER else found).append(relative(rel))
                else:
                    require(False, "special_file", rel)
    return sorted(found), sorted(excluded)


def _shards(campaign_id, path):
    """Each shard's loaded campaign, keyed by shard number; every shard shares one source root."""

    from .. import campaign_layout
    from ..campaign.configuration import load_campaign_for_replay
    from ..database import campaigns

    row = campaigns.get(campaign_id, path=path)
    if row is None:
        raise Failure("campaign", campaign_id)
    shards = {}
    for index, config in enumerate(campaign_layout.config_paths(campaign_id, row["shards"])):
        shards[index] = load_campaign_for_replay(config)
    roots = {shard.source_root.resolve() for shard in shards.values()}
    require(len(roots) == 1, "source_root", "Every shard of a campaign shares one source root")
    return row["skill"], shards


def _authored(campaign_id, skill, shards, path):
    """The authored working file of each Markdown file whose author task is done, keyed by its source path."""

    from ..database import tasks

    found = {}
    for task in tasks.listing(campaign_id, kinds=("author",), states=("done",), path=path):
        head, _, rel = task.subject.partition("/")
        require(head == skill and rel, "subject", task.subject)
        record = task.result if isinstance(task.result, dict) else {}
        require(isinstance(record.get("working_path"), str) and isinstance(record.get("rendered_sha256"), str),
                "completion", task.subject)
        working = within(shards[task.shard].root, record["working_path"])
        found[relative(rel)] = {"task_id": task.task_id, "shard": task.shard, "working": working,
                                "sha256": record["rendered_sha256"]}
    return found


def _read(root, rel, authored):
    """A file's bytes and where they came from: the authored working file when its task is done, else the source."""

    origin = authored.get(rel)
    if origin is None:
        return within(root, rel).read_bytes(), {"from": "source"}
    raw = origin["working"].read_bytes()
    require(sha(raw) == origin["sha256"], "authored_drift", rel)
    return raw, {"from": "authored", "task_id": origin["task_id"], "shard": origin["shard"],
                 "working": stored(origin["working"])}


def _code(raw, item):
    """One code block of a unit with its fence label, normalized language, syntax class and the parser that decided
    the class (None when no parser reads the language); ``inferred`` is None until ``code_language.infer`` gives a
    fence with no label its language."""

    content = code_syntax.content(raw[item["start"]:item["end"]], item["fenced"], item["closed"])
    result = code_syntax.classify(content, item["language"])
    return {"start": item["start"], "end": item["end"], "fenced": item["fenced"], "closed": item["closed"],
            "label": item["language"], "language": result["language"], "class": result["class"],
            "parser": result["parser"], "detail": result["detail"], "inferred": None}


def _units(raw, kind, max_lines, counter):
    """A file's units with their IDs: a parsed file's units, or one unit holding a whole file."""

    if kind not in PARSED:
        counter[0] += 1
        size = lines(raw)
        return [], [{"id": f"u{counter[0]}", "kind": "file", "start": 0, "end": len(raw), "lines": size,
                     "sha256": sha(raw), "blocks": [], "ancestry": [], "code": [], "oversized": size > max_lines,
                     "parts": []}]
    blocks = markdown.blocks(raw)
    found = units.units(raw, blocks, max_lines)
    for unit in found:
        counter[0] += 1
        unit["id"] = f"u{counter[0]}"
        unit["code"] = [_code(raw, item) for item in unit["code"]]
        for number, part in enumerate(unit["parts"], start=1):
            part["id"] = f"{unit['id']}.{number}"
    return blocks, found


def build(campaign_id, conformance_policy, *, path=None):
    """The sealed inventory of one campaign's source root."""

    conformance_policy = policy(conformance_policy)
    skill, shards = _shards(campaign_id, path)
    root = no_links(next(iter(shards.values())).source_root)
    require(root.is_dir(), "source_root", stored(root))
    authored = _authored(campaign_id, skill, shards, path)
    files, excluded = walk(root)
    require(set(authored) <= set(files), "authored_source", sorted(set(authored) - set(files))[:5])
    sources, total, counter, roots = [], 0, [0], product_roots(files)
    for rel in files:
        raw, origin = _read(root, rel, authored)
        total += len(raw)
        require(total <= LIMIT, "inventory_limit", "The source root passes 256 MiB")
        kind = role(rel, roots)
        blocks, found = _units(raw, kind, conformance_policy["max_lines"], counter)
        sources.append({"path": rel, "role": kind, "origin": origin, "sha256": sha(raw), "size": len(raw),
                        "lines": lines(raw), "bytes": encode(raw), "blocks": blocks, "units": found})
    code_language.infer(sources, skill, roots)
    return seal("inventory", campaign_id=campaign_id, skill=skill, root=stored(root), policy=conformance_policy,
                sources=sources, exclusions=excluded)


def source_bytes(source):
    return decode(source["bytes"])


def unit_index(inventory):
    """Every unit and part by ID, with the path of the file that holds it."""

    index = {}
    for source in inventory["sources"]:
        for unit in source["units"]:
            index[unit["id"]] = (source["path"], unit)
            for part in unit["parts"]:
                index[part["id"]] = (source["path"], part)
    return index


def fresh(inventory):
    """The files whose live bytes no longer match the inventory: changed, missing or added, by path."""

    checked(inventory, "inventory")
    root = located(inventory["root"])
    live, _excluded = walk(root)
    recorded = {source["path"]: source for source in inventory["sources"]}
    changed = sorted(set(live) ^ set(recorded))
    for rel, source in recorded.items():
        if rel not in live:
            continue
        origin = source["origin"]
        target = located(origin["working"]) if origin["from"] == "authored" else within(root, rel)
        if not target.is_file() or sha(target.read_bytes()) != source["sha256"]:
            changed.append(rel)
    return sorted(set(changed))


def findings(inventory):
    """The source-defect findings of every file, each with the unit it falls in. A Markdown file's links are read
    against the whole source tree, so a link the source already breaks is a finding that a repair can cite."""

    # Navigation reads this module's catalog pattern, so it loads once this module has.
    from . import navigation

    checked(inventory, "inventory")
    tree = {source["path"]: source_bytes(source) for source in inventory["sources"]}
    fragments = navigation.names(tree)
    found = []
    for source in inventory["sources"]:
        raw = tree[source["path"]]
        reported = defects.artifact(source["path"], source["role"])
        if source["role"] in PARSED:
            items = [dict(item, content=code_syntax.content(raw[item["start"]:item["end"]], item["fenced"],
                                                            item["closed"]), language_name=item["language"])
                     for unit in source["units"] for item in unit["code"]]
            prose = reprose.prose_code(raw, source["path"], source["blocks"])
            reported += defects.markdown(source["path"], raw, source["blocks"], items, prose)
            reported += defects.links(source["path"], raw, navigation.broken(source["path"], tree, fragments))
            reported.sort(key=lambda item: (item["line"], item["offset"], item["code"], item["detail"]))
        for finding in reported:
            owner = next((unit for unit in source["units"] if unit["start"] <= finding["offset"] < max(
                unit["end"], unit["start"] + 1)), None)
            if owner is None:
                raise Failure("finding_unit", f"{source['path']} line {finding['line']}")
            found.append(dict(finding, unit=owner["id"]))
    return found
