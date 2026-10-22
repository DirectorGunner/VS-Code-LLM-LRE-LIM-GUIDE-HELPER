"""Promote a draft: a new plan with the owner's approval recorded, or each line's task inserted into its plan.

promote checks the draft again and refuses on any problem, so a model that wrote the draft by hand or by script still
cannot create a bad plan. A new plan's tasks go into TASKLIST.json in promote order and the plan is created by the
route `scope plan create --input_json` takes, from PLAN_INITIALIZE.json beside it. A plan's new tasks are created by
the writer `scope task create` uses and placed by the writer `scope plan task_reorder` uses, one write per line, and
each line leaves the draft as its task lands, so after a refusal the draft holds exactly the lines still to promote.
Promoted lines are kept in DRAFT_PROMOTED_<yyyyMMddHHmmss>.jsonl beside the draft.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from kaizen_components.db import read_retry
from kaizen_components.denials import KaizenDenied
from kaizen_components.language_text import command, word
from kaizen_components.planning_support import reject_unknown
from kaizen_components.scope.draft_check import check, plan_tasks, state
from kaizen_components.scope.draft_file import TASK_FIELDS, Draft, Line, placed, render, write_lines
from kaizen_components.scope.draft_verbs import open_draft
from kaizen_components.scope.work_initialization import PLAN_INITIALIZE, TASKLIST


def _promoted_file(draft: Draft) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    return draft.folder / f"DRAFT_PROMOTED_{stamp}.jsonl"


def _task(line: Line) -> dict[str, Any]:
    fields = line.parsed
    return {name: fields[name] for name in TASK_FIELDS if name in fields}


def _record_approval(plan_id: str, approval: str, tasks: int, evidence: str) -> str:
    """Ask the approval question on the plan and record the owner's words as its approved answer, as `scope question
    ask` and `scope answer create` record a plan's approval. The question is asked at the plan's current revision."""

    from kaizen_components.plan_task_support import _plan_row
    from kaizen_components.scope.plan_qa_records import plan_qa
    from kaizen_components.scope.service import _question_args

    revision = read_retry(lambda conn: _plan_row(conn, plan_id))["current_revision_id"]
    question = word('runtime.scope.draft.approval_question', tasks=tasks, draft=evidence, plan_id=plan_id)
    asked = plan_qa(_question_args("add", plan_id, body=question, expected_content_hash=None,
                                   expected_record_revision_id=revision))
    plan_qa(_question_args("answer", asked["id"], body=approval, decision="approved", evidence_ref=evidence,
                           turn_id=None, answered_by="owner"))
    return asked["id"]


def _create(record_id: str, draft: Draft, order: list[Line], approval: Any) -> dict[str, Any]:
    if not isinstance(approval, str) or not approval.strip():
        raise KaizenDenied("DENIED_REQUIRED_FIELDS", {"fields": ["approval"], "required_action": word(
            'runtime.scope.draft.approval_required')}, exit_code=2)
    initialize, tasklist = draft.folder / PLAN_INITIALIZE, draft.folder / TASKLIST
    if not initialize.is_file():
        raise KaizenDenied("DENIED_DRAFT_INITIALIZE_MISSING", {"work_path": draft.work_path, "required_action": word(
            'runtime.scope.draft.initialize_missing', work_path=draft.work_path)}, exit_code=2)
    if tasklist.exists():
        shown = f"{draft.work_path}/{TASKLIST}"
        raise KaizenDenied("DENIED_DRAFT_TASKLIST_PRESENT", {"path": shown, "required_action": word(
            'runtime.scope.draft.tasklist_present', path=shown,
            command_create=f"kaizen.py {command('scope', 'plan', 'create')}")}, exit_code=2)
    from kaizen_components.savmi.contract import LEAVES
    from kaizen_components.scope.plan_request_routes import create_from_files

    tasklist.write_bytes((json.dumps({"tasks": [_task(line) for line in order]}, ensure_ascii=False, indent=2)
                          + "\n").encode("utf-8"))
    try:
        created = create_from_files(str(initialize), LEAVES[("scope", "plan", "create")], "plan", permids=False)
    except BaseException:
        # Nothing was written, so the list goes too and the draft stays the one source.
        tasklist.unlink(missing_ok=True)
        raise
    promoted = _promoted_file(draft)
    draft.path.replace(promoted)
    evidence = f"{draft.work_path}/{promoted.name}"
    question_id = _record_approval(created["id"], approval.strip(), len(order), evidence)
    return {"status": "OK", "id": record_id, "plan_id": created["id"], "plan": created, "promoted": evidence,
            "question_id": question_id, "promoted_tasks": len(order), "tasks": 0, "problems": 0,
            "state": word('runtime.scope.draft.state_promoted', tasks=len(order), plan_id=created["id"])}


def _stopped(line: Line, denied: KaizenDenied, results: list[dict[str, Any]], remaining: list[Line]) -> KaizenDenied:
    return KaizenDenied("DENIED_DRAFT_STOPPED", {
        "line": line.number, "key": line.key, "refusal": denied.payload(), "results": results,
        "remaining": len(remaining), "required_action": word('runtime.scope.draft.stopped')}, exit_code=denied.exit_code)


def _insert(record_id: str, draft: Draft, sequence: list[tuple[str, Any]], lines: list[Line],
            approval: Any) -> dict[str, Any]:
    from kaizen_components.plan_task_support import _plan_row
    from kaizen_components.scope.task_creation import create_task
    from kaizen_components.scope.task_order_records import reorder_tasks

    plan_id = draft.plan_id
    assert plan_id is not None  # promote inserts only into the plan that holds the draft
    revision = read_retry(lambda conn: _plan_row(conn, plan_id))["current_revision_id"]
    promoted = _promoted_file(draft)
    remaining = list(lines)
    results: list[dict[str, Any]] = []
    # The task each line goes after: the task or promoted line before it in promote order, or none to go first.
    previous: str | None = None
    for kind, item in sequence:
        if kind == "task":
            previous = item
            continue
        try:
            created = create_task({"plan_id": plan_id, "expected_plan_revision_id": revision, **_task(item)})
        except KaizenDenied as denied:
            raise _stopped(item, denied, results, remaining) from denied
        remaining.remove(item)
        write_lines(draft.path, remaining)
        with promoted.open("ab") as kept:
            kept.write((render(item) + "\n").encode("utf-8"))
        anchor = {"after_task_id": previous} if previous is not None else {}
        try:
            reorder_tasks(plan_id, {"expected_revision_id": revision, "task_ids": [created["id"]], **anchor})
        except KaizenDenied as denied:
            results.append({"line": item.number, "key": item.key, "task_id": created["id"], "placed": False})
            raise _stopped(item, denied, results, remaining) from denied
        results.append({"line": item.number, "key": item.key, "task_id": created["id"],
                         "task_number": created["task_number"], "after_task_id": previous})
        previous = created["id"]
    if not remaining:
        draft.path.unlink(missing_ok=True)
    evidence = f"{draft.work_path}/{promoted.name}"
    answer = {"status": "OK", "id": record_id, "plan_id": plan_id, "promoted": evidence, "results": results,
              "promoted_tasks": len(results), "tasks": 0, "problems": 0,
              "state": word('runtime.scope.draft.state_promoted', tasks=len(results), plan_id=plan_id)}
    if isinstance(approval, str) and approval.strip():
        answer["question_id"] = _record_approval(plan_id, approval.strip(), len(results), evidence)
    return answer


def promote(record_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Check the draft again and refuse on any problem, then create its plan or insert its tasks."""

    reject_unknown(payload, ("approval",))
    draft, lines, raw = open_draft(record_id)
    if not lines:
        raise KaizenDenied("DENIED_DRAFT_EMPTY", {"draft": draft.shown, "required_action": word(
            'runtime.scope.draft.empty', command_add=f"kaizen.py {command('scope', 'plan', 'draft_add')}")}, exit_code=2)

    def read(conn: Any) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        return check(conn, draft, lines, raw), plan_tasks(conn, draft)

    problems, rows = read_retry(read)
    if problems:
        raise KaizenDenied("DENIED_DRAFT_PROBLEMS", {
            "draft": draft.shown, "problem_list": problems, **state(lines, problems),
            "required_action": word('runtime.scope.draft.problems',
                                    command_check=f"kaizen.py {command('scope', 'plan', 'draft_check')}")}, exit_code=2)
    sequence, _unplaced = placed(lines, [row["id"] for row in rows])
    if draft.plan_id is None:
        return _create(record_id, draft, [item for kind, item in sequence if kind == "line"], payload.get("approval"))
    return _insert(record_id, draft, sequence, lines, payload.get("approval"))


__all__ = ["promote"]
