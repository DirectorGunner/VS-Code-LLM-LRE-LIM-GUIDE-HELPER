"""A conformance campaign of its own for each test: a source tree, authored bytes for the Markdown files a test names,
its own campaign database, and a scripted model caller.

``Campaign`` points both campaign anchors, and so the campaign database, inside the test's own folder
(``campaign_fixture``), so the real inventory, pipeline, deployment and service act on this campaign alone.
``Campaign.author`` finishes one author task with authored bytes in the campaign's working folder, as an accepted
completion leaves them, and ``Campaign.drive`` claims the conformance steps as worker 0 of each named controller in
turn and runs each through the pipeline until none is left. ``Scripted`` answers the three model roles with the
test's functions, each answer checked by the model contract on receipt as a provider's is. ``place``, ``accept`` and
``no_repairs`` are the plain answers: every file of a batch whole in a declared area, with the engine's split parts in
place of a unit it split and the units it retired left out, every review item accepted with no fixes, and no repair.
"""

import hashlib
import os
import posixpath
import tempfile
import threading
from pathlib import Path

from kaizen_components.reprose_engine.conformance import deployment, inventory, model_contract, pipeline, service
from kaizen_components.reprose_engine.conformance.contracts import Failure, load_json
from kaizen_components.reprose_engine.conformance.paths import artifacts
from kaizen_components.reprose_engine.database import campaigns, connection, tasks
from . import campaign_fixture

SKILL = "fixture"
LEASE = 600.0
# The worker that records authored files, as the integrate command does outside a controller.
AUTHOR = "fixture-author/0"
URL = "https://example.com/docs"
REVIEWER = "fixture reviewer"
EVIDENCE = "Read the item with its text, sources and summary; it says what it holds."
RETIRED_BODY = "The skill profile regenerates the entrypoint's router from the areas."


def write(root, files):
    """Write each file of a tree, ``files`` mapping its path below ``root`` to its bytes or text."""

    for rel, value in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(value.encode("utf-8") if isinstance(value, str) else value)


def scratch(case, prefix):
    """A folder of the test's own below the run's fixture root, removed when the test ends."""

    parent = Path(os.environ.get("KAIZEN_TEST_FIXTURE_ROOT") or tempfile.gettempdir())
    parent.mkdir(parents=True, exist_ok=True)
    folder = tempfile.TemporaryDirectory(dir=parent, prefix=prefix)
    case.addCleanup(folder.cleanup)
    return Path(folder.name).resolve()


class Campaign:
    """One registered campaign over a source tree, in the test's own folder with its own campaign database."""

    def __init__(self, case, files, *, authored=None, skill=SKILL):
        self.base = scratch(case, "conformance-")
        self.source = self.base / "source"
        write(self.source, files)
        self.skill = skill
        self.pair, _answer = campaign_fixture.initialize(case, self.base, self.source, skill)
        self.campaign_id = self.pair.campaign_id
        self.database = connection.database_path()
        self.database.relative_to(self.base)
        self.folder = artifacts(self.campaign_id)
        for rel, raw in (authored or {}).items():
            self.author(rel, raw)

    def author(self, rel, raw):
        """Finish the author task of one Markdown file with authored bytes, written to the working file its
        completion record names."""

        raw = raw.encode("utf-8") if isinstance(raw, str) else raw
        subject = f"{self.skill}/{rel}"
        record = {"rel": subject, "state": "completed", "working_path": f"working/{rel}",
                  "rendered_sha256": hashlib.sha256(raw).hexdigest(), "rendered_bytes": len(raw)}
        working = self.pair.work_folder / "working" / rel
        return tasks.finish_subject(self.campaign_id, subject, AUTHOR, record, output=(working, raw),
                                    path=self.database)

    def author_all(self, rewrites=None):
        """Finish every ready author task, each file with its rewrite from ``rewrites`` or its source bytes."""

        rewrites = rewrites or {}
        for task in tasks.listing(self.campaign_id, kinds=("author",), states=("ready",), path=self.database):
            rel = task.subject.split("/", 1)[1]
            self.author(rel, rewrites.get(rel, (self.source / rel).read_bytes()))

    def start(self):
        """Start conformance now, as the campaign command's ``conformance start`` does."""

        return service.start(self.campaign_id, path=self.database)

    def stage(self):
        row = campaigns.get(self.campaign_id, path=self.database)
        if row is None:
            raise AssertionError(f"{self.campaign_id} is not registered")
        return row["stage"]

    def inventory(self, max_lines=100):
        return inventory.build(self.campaign_id, {"profile": "skill", "max_lines": max_lines}, path=self.database)

    def tasks(self, kinds=None, states=None):
        return tasks.listing(self.campaign_id, kinds=kinds, states=states, path=self.database)

    def read(self, name):
        return load_json(self.folder / name)

    def drive(self, caller, controllers=("fixture-a",), *, limit=200):
        """Claim the conformance steps as worker 0 of each named controller in turn and run each through the
        pipeline until no step is claimable, returning every outcome with the holder that ran it."""

        holders = [tasks.holder_for(name, 0) for name in controllers]
        outcomes, idle, turn = [], 0, 0
        while idle < len(holders):
            if len(outcomes) >= limit:
                raise AssertionError(f"the conformance steps did not settle within {limit} runs")
            holder = holders[turn % len(holders)]
            turn += 1
            task = tasks.claim(self.campaign_id, holder, lease_seconds=LEASE, kinds=pipeline.STEP_KINDS,
                               path=self.database)
            if task is None:
                idle += 1
                continue
            idle = 0
            outcomes.append({**pipeline.run(task, holder, caller, path=self.database), "holder": holder})
        return outcomes

    def approve(self, target):
        """A demonstration approval for a scratch target, which carries no owner words."""

        return deployment.approve(self.campaign_id, target, demonstration=True, path=self.database)

    def deploy(self, *, every=True, should_stop=None):
        return deployment.deploy(self.campaign_id, every=every, should_stop=should_stop, path=self.database)


class Scripted:
    """A model caller answering each role with the test's function of the request. Each request must fit the request
    bound, each answer is checked by the model contract on receipt, and every call is recorded."""

    def __init__(self, decompose=None, repair=None, review=None):
        self.roles = {"decompose": decompose or place(), "repair": repair or no_repairs, "review": review or accept}
        self.calls = []
        self.cleanup_proven = True
        self._cancel = threading.Event()

    def cancel(self):
        self._cancel.set()

    def call(self, role, request, *, task_id=None):
        if self._cancel.is_set():
            raise Failure("cancelled", role)
        model_contract.prompt(role, request)
        self.calls.append({"role": role, "request": request, "task_id": task_id})
        return model_contract.answer(role, self.roles[role](request))

    def requests(self, role):
        return [call["request"] for call in self.calls if call["role"] == role]


def summary(path):
    """An "Open when" summary from a path's last part."""

    words = posixpath.splitext(posixpath.basename(path))[0].replace("-", " ").replace("_", " ")
    return f"Open when you need {words}."


def topic(folder):
    return posixpath.basename(folder).replace("-", " ").replace("_", " ").title()


def place(*, moves=None, titles=(), extra=None, profile=None):
    """A decompose answer: each file of the batch whole at its path, or where ``moves`` puts it, with Markdown outside
    ``references/`` moved below it, each unit the engine split placed through its parts and each unit the engine
    retired left out; each folder holding a Markdown output declared as an area with an ``INDEX.md`` router, with each
    parent folder below ``references``; the entrypoint's body units retired as navigation the profile regenerates;
    the output paths ``titles`` gives; and, for the batch asked, the profile values, updated with ``profile``.
    ``extra`` adds to the answer's lists by name."""

    moves = moves or {}

    def answer(request):
        outputs, retirements, folders = [], [], []
        retired = {item["target"] for item in request["fixed"]["retirements"]}
        split = {item["unit"]: [part["id"] for part in item["parts"]] for item in request["restructures"]}
        for source in request["sources"]:
            path = source["path"]
            units = [ref for unit in source["units"] if unit["id"] not in retired
                     for ref in split.get(unit["id"], [unit["id"]])]
            if source["role"] == "entrypoint":
                retirements += [{"target": unit["id"], "kind": "navigation", "reason": RETIRED_BODY}
                                for unit in source["units"] if unit["kind"] != "front_matter"
                                and unit["id"] not in retired]
                continue
            if not units:
                continue
            if source["role"] == "artifact":
                retirements.append({"target": path, "kind": "artifact",
                                    "reason": "A retrieval corpus is no reference a model reads."})
                continue
            target = moves.get(path, path)
            markdown = source["role"] == "markdown"
            if markdown and not target.startswith("references/"):
                target = "references/" + target
            outputs.append({"path": target, "units": units, "summary": summary(target) if markdown else None})
            if markdown:
                folders.append(posixpath.dirname(target))
        declared = {item["path"] for item in request["areas"]}
        areas = []
        for folder in folders:
            # The folder itself, then each parent below references; references is an area only for files in it.
            chain, current = [], folder
            while current and current not in declared and (current == folder or current != "references"):
                chain.append(current)
                current = posixpath.dirname(current)
            for item in reversed(chain):
                declared.add(item)
                areas.append({"path": item, "topic": topic(item), "summary": f"Open when you work with "
                              f"{topic(item).lower()}.", "router": f"{item}/INDEX.md"})
        value = {"outputs": outputs, "areas": areas, "retirements": retirements, "titles": list(titles),
                 "profile": None}
        if request["profile"] is not None:
            value["profile"] = {"description": "Use when reading or writing items of the fixture queue.",
                                "metadata": [], "last_updated": request["profile"]["today"],
                                "documentation_url": URL, "translations": [], "product_roots": [],
                                **(profile or {})}
        for name, items in (extra or {}).items():
            value[name] = value[name] + list(items)
        return value

    return answer


def accept(request):
    return {"decisions": [{"id": item["id"], "reviewer": REVIEWER, "result": "accepted", "evidence": EVIDENCE,
                           "fixes": []} for item in request["items"]]}


def no_repairs(request):
    return {"repairs": []}
