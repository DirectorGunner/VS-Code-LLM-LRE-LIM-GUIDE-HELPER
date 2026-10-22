"""Deployment: the owner's approval of one reviewed candidate for one target root, and the deploy tasks it creates.

Approval needs a campaign waiting for review whose review accepts every item of the verification of exactly its
candidate, a staged tree on disk holding exactly the candidate's files, and a target the source guard allows. It plans
one deploy task per file to create, edit or retire (``tasks.plan``), saves the sealed plan in ``deploy/plan.json``,
and in one transaction inserts the tasks, records the approval and moves the campaign to ``deploying``. The approval
holds the owner's words, or marks a demonstration approval for a scratch target, which carries none, with the time,
the target and the digests of the candidate, the review and the plan.

Deploying runs the next ready deploy task, or every one, in plan order. Each run first refuses when the candidate, its
staged files, the review, the plan or the deploy tasks changed after approval. It trusts the approved artifacts by
their digests (``sealed``), so a change to the engine after approval does not strand the campaign. Each task writes,
retires or, when its live file changed since approval, skips and reports its file (``apply.apply``), and finishes or
is skipped with that outcome, so the other files deploy. Pass two revisits skipped paths under the same approved
hash preconditions and preserves unresolved live edits. A file system error stops the run and leaves its task ready,
and so does the caller's stop, asked before each file; running the deployment again continues. When no deploy task is
left, the target is compared with the candidate byte for byte, the sealed deployment saved in
``deploy/deployment.json`` reports every skipped file and every other difference. Only a matching target completes.
There are no rollback copies: the campaign's source copy is the backup.
"""

import os
from time import perf_counter

from kaizen_components.paths import shown_error, shown_path

from . import apply, source_guard
from . import tasks as plans
from .contracts import Failure, checked, load_json, require, seal, sealed, sha
from .inventory import walk
from .paths import artifacts, located, no_links, stored, within, write_json

# The owner's words in an approval, in characters.
WORDS = (1, 1000)
STAGED = "candidate"
PLAN = "deploy/plan.json"
DEPLOYMENT = "deploy/deployment.json"
# The reason a deploy task is skipped: its live file changed since approval.
LIVE_CHANGED = "live-changed"
# The changed staged files a refusal names.
SHOWN = 20


def _campaign(campaign_id, stage, path):
    """The campaign's row when the campaign database registers it at ``stage``."""

    from ..database import campaigns
    row = campaigns.get(campaign_id, path=path)
    if row is None:
        raise Failure("campaign", f"{campaign_id} is not a registered campaign")
    require(row["stage"] == stage, "stage", f"{campaign_id} is {row['stage']}, not {stage}")
    return row


def _load(folder, name, kind):
    path = folder / name
    require(path.is_file(), "artifact_missing", f"{kind}: {shown_path(path)}")
    return load_json(path)


def _approved(folder, name, kind, digest):
    """An approved artifact on disk, refused unless it is sealed and is the one the approval names."""

    value = sealed(_load(folder, name, kind), kind)
    require(value["digest"] == digest, "changed_after_approval", f"the {kind} changed after approval")
    return value


def _staged(folder, candidate):
    """The staged tree, refused unless it holds exactly the candidate's files with their bytes."""

    staged = folder / STAGED
    require(staged.is_dir(), "staged_changed", f"the staged candidate {shown_path(staged)} is missing")
    present = walk(staged)[0]
    expected = {record["path"]: record["sha256"] for record in candidate["outputs"]}
    changed = sorted(set(present) ^ set(expected))
    changed += sorted(rel for rel in set(present) & set(expected)
                      if sha(within(staged, rel).read_bytes()) != expected[rel])
    require(not changed, "staged_changed",
            f"{len(changed)} staged files differ from the candidate: {', '.join(changed[:SHOWN])}")
    return staged


def approve(campaign_id, target, *, words=None, demonstration=False, path=None):
    """Approve one campaign's reviewed candidate for one target root and create its deploy tasks.

    ``words`` are the owner's words; a demonstration approval passes ``demonstration`` and no words. Returns the
    target's stored form, the saved plan, the deploy tasks by action and the approval.
    """

    from ..database import campaigns
    from ..database.connection import now, transaction
    require(type(demonstration) is bool, "approval", "demonstration is true or false")
    if demonstration:
        require(words is None, "approval_words", "a demonstration approval carries no owner words")
    else:
        require(isinstance(words, str) and len(words.strip()) >= WORDS[0] and len(words) <= WORDS[1],
                "approval_words", f"the owner's approval holds the owner's words, {WORDS[0]} to {WORDS[1]} characters")
    _campaign(campaign_id, "review", path)
    folder = artifacts(campaign_id)
    candidate = checked(_load(folder, "candidate.json", "candidate"), "candidate")
    verification = checked(_load(folder, "verification.json", "verification"), "verification")
    reviewed = checked(_load(folder, "review.json", "review"), "review")
    root = no_links(target)
    source_guard.check([root], path=path)
    _staged(folder, candidate)
    plan = plans.plan(candidate, verification, reviewed, root)
    write_json(folder / PLAN, plan)
    approval = {"by": "demonstration" if demonstration else "owner", "words": words, "at": now(),
                "target": plan["target"], "candidate_digest": candidate["digest"], "review_digest": reviewed["digest"],
                "plan_digest": plan["digest"]}
    with transaction(path) as connection:
        plans.insert(connection, campaign_id, plan)
        campaigns.record_approval(connection, campaign_id, approval)
        campaigns.set_stage(connection, campaign_id, "deploying")
    counts = {action: 0 for action in ("create", "edit", "retire")}
    for item in plan["tasks"]:
        counts[item["action"]] += 1
    return {"campaign_id": campaign_id, "target": plan["target"], "plan": stored(folder / PLAN), "tasks": counts,
            "approval": approval}


def _finish(campaign_id, folder, candidate, plan, target, path):
    """Record target comparison and complete only when no skipped file or other difference remains."""

    from ..database import campaigns, tasks
    from ..database.connection import transaction
    rows = plans.active(campaign_id, path=path)
    skipped = {row.subject for row in rows if row.state == "skipped"}
    expected = {record["path"]: record["sha256"] for record in candidate["outputs"]}
    live = {rel: sha(within(target, rel).read_bytes()) for rel in (walk(target)[0] if target.exists() else [])}
    differences = [{"path": rel, "expected": expected.get(rel), "found": live.get(rel)}
                   for rel in sorted(set(expected) | set(live))
                   if expected.get(rel) != live.get(rel) and rel not in skipped]
    condition = "differs" if differences else "skipped" if skipped else "matched"
    deployment = seal("deployment", plan_digest=plan["digest"], outcomes=[row.result for row in rows],
                      differences=differences, condition=condition)
    write_json(folder / DEPLOYMENT, deployment)
    if condition == "matched":
        with transaction(path) as connection:
            campaigns.set_stage(connection, campaign_id, "complete")
    return {"path": stored(folder / DEPLOYMENT), "condition": condition, "skipped": sorted(skipped),
            "differences": differences}


def _outcome(campaign_id, row, holder, outcome, path):
    """Record the latest file outcome and its pass without changing the approved write preconditions."""

    from ..database import records, tasks
    from ..database.connection import encode, transaction

    if outcome["outcome"] != "skipped":
        tasks.finish_subject(campaign_id, row.subject, holder, outcome, kind="deploy", path=path)
    elif row.state != "skipped":
        tasks.skip_subject(campaign_id, row.subject, reason=LIVE_CHANGED, result=outcome, kind="deploy", path=path)
    else:
        with transaction(path) as connection:
            connection.execute("UPDATE tasks SET result = ? WHERE task_id = ? AND state = 'skipped'",
                               (encode(outcome), row.task_id))
            records.add_event(connection, campaign_id, "deployment-conflict", outcome, task_id=row.task_id)


def _pass(campaign_id, rows, target, staged, planned, holder, number, every, should_stop, path):
    """One bounded traversal of ready work or of the skipped paths remaining for pass two."""

    from ..database import records, tasks
    from ..database.connection import transaction

    started = perf_counter()
    outcomes, error, stopped = [], None, False
    for row in rows:
        if should_stop is not None and should_stop():
            stopped = True
            break
        try:
            outcome = {**apply.apply(target, staged, planned[row.subject]), "pass": number}
        except OSError as exc:
            error = {"path": row.subject, "error": shown_error(exc)}
            break
        try:
            _outcome(campaign_id, row, holder, outcome, path)
        except tasks.TaskRefused as exc:
            if exc.reason != "state":
                raise
        outcomes.append(outcome)
        if not every:
            break
    metrics = {"pass": number, "attempted": len(outcomes),
               "written": sum(item["outcome"] == "written" for item in outcomes),
               "retired": sum(item["outcome"] == "retired" for item in outcomes),
               "skipped": sum(item["outcome"] == "skipped" for item in outcomes),
               "seconds": round(perf_counter() - started, 6), "stopped": stopped, "error": error}
    with transaction(path) as connection:
        records.add_event(connection, campaign_id, "deployment-pass", metrics)
    return outcomes, error, stopped, metrics


def deploy(campaign_id, *, every=False, should_stop=None, path=None):
    """Run the next ready deploy task of one approved campaign, or with ``every`` all of them, in plan order.

    ``should_stop``, when given, is asked before each file, and a true answer ends the run there with the remaining
    tasks ready for the next run. Returns this run's file outcomes, how many deploy tasks remain, the file system
    error that stopped the run or None, whether ``should_stop`` stopped it, and, once no deploy task is left, the
    deployment comparison. Skipped paths remain pending for pass two; each pass reports time and file outcomes.
    """

    from ..database import tasks
    require(type(every) is bool, "deploy", "every is true or false")
    require(should_stop is None or callable(should_stop), "deploy", "should_stop is None or a callable")
    approval = _campaign(campaign_id, "deploying", path)["approval"]
    require(isinstance(approval, dict), "approval", f"{campaign_id} has no approval")
    folder = artifacts(campaign_id)
    candidate = _approved(folder, "candidate.json", "candidate", approval["candidate_digest"])
    reviewed = _approved(folder, "review.json", "review", approval["review_digest"])
    plan = _approved(folder, PLAN, "deploy_plan", approval["plan_digest"])
    require(plan["candidate_digest"] == candidate["digest"] and plan["review_digest"] == reviewed["digest"]
            and reviewed["candidate_digest"] == candidate["digest"], "changed_after_approval",
            "the approved artifacts no longer bind each other")
    staged = _staged(folder, candidate)
    rows = plans.active(campaign_id, path=path)
    require([(row.shard, row.subject, row.position, row.input_sha256) for row in rows]
            == [(0, item["path"], index, item["live"]) for index, item in enumerate(plan["tasks"])],
            "changed_after_approval", "the deploy tasks are not the approved plan's")
    target = located(plan["target"])
    source_guard.check([target], path=path)
    planned = {item["path"]: item for item in plan["tasks"]}
    holder = tasks.holder_for(f"deploy-{os.getpid()}", 0)
    outcomes, passes, error, stopped = [], [], None, False
    for number, state in ((1, "ready"), (2, "skipped")):
        rows = plans.active(campaign_id, states=(state,), path=path)
        if not rows:
            continue
        if number == 2 and plans.active(campaign_id, states=("ready", "claimed"), path=path):
            break
        part, error, stopped, metrics = _pass(
            campaign_id, rows, target, staged, planned, holder, number, every, should_stop, path)
        outcomes.extend(part)
        passes.append(metrics)
        if error is not None or stopped or not every:
            break
    waiting = plans.active(campaign_id, states=("ready", "claimed", "set_aside"), path=path)
    remaining = len(waiting) + len(plans.active(campaign_id, states=("skipped",), path=path))
    deployment = None if waiting or error is not None or stopped \
        else _finish(campaign_id, folder, candidate, plan, target, path)
    return {"campaign_id": campaign_id, "target": plan["target"], "outcomes": outcomes, "remaining": remaining,
            "error": error, "stopped": stopped, "deployment": deployment, "passes": passes}
