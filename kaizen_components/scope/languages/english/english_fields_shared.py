# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English payload field names of the scope family and the description shared by every leaf that takes them."""

from __future__ import annotations

# Field names, shared descriptions, and leaf-specific descriptions.
PACK: dict[str, str] = {
    "field.design_spec_path": "design_spec_path",
    "field.expected_record_revision_id": "expected_record_revision_id",
    "field.expected_record_revision_id.help": "the current revision id of the goal, program, plan or research record the question is asked of, read from that area's `return` verb",
    "field.plan.title": "one-line plan name",
    "field.plan.summary": "what the plan achieves",
    "field.plan.body": "the plan text: facts, tasks, and completion criteria",
    "field.plan.plan_group_id": "the group this plan belongs to. A group holds one program, admitted when the group's second plan or research record is created, and the group's records are its members",
    "field.record.executor": "owner|model|either; unassigned when omitted",
    "field.record.doctrine_ids": "the published rules and definitions the record's work follows, as an array of display ids such as KAI-001, or of permanent ids with --permids. Each must be published. At least one is required to create the record. On revise, the current list when omitted, and an empty list is refused",
    "field.plan.tasks": "the plan's tasks, which run in list order, read from TASKLIST.json beside PLAN_INITIALIZE.json at creation, or from a TASKLIST_REVISION_<yyyyMMddHHmmss>.json file at revision, where an entry naming an existing task id revises that task; at least one task, each an object with title, summary, action, target, optional body, and destination for a move",
    "field.plan.work_path": "the plan's work folder as work/<folder name>, accepted once from a PLAN_BIND_<yyyyMMddHHmmss>.json file placed directly in any work folder, while the plan has none",
    "field.research.title": "one-line research name",
    "field.research.summary": "what the research establishes",
    "field.research.body": "the research text: the part of the specification it defines, its questions, sources and intake, and any test or trial edits it carries",
    "field.research.plan_group_id": "the group this research record belongs to. A group holds one program, admitted when the group's second plan or research record is created, and the group's records are its members",
    "field.research.tasks": "the record's tasks, which run in list order, read from TASKLIST.json beside PLAN_INITIALIZE.json at creation, or from a TASKLIST_REVISION_<yyyyMMddHHmmss>.json file at revision, where an entry naming an existing task id revises that task; at least one task, each an object with title, summary, action, target, optional body, and destination for a move",
    "field.research.work_path": "the record's work folder as work/<folder name>, accepted once from a PLAN_BIND_<yyyyMMddHHmmss>.json file placed directly in any work folder, while the record has none",
    "field.program.title": "one-line program name",
    "field.program.summary": "what the program achieves",
    "field.program.body": "the program text",
    "field.program.members": "the records the program runs, as an ordered array of objects with plan_id and plan_revision_id, an exact revision of a plan or research record in the program's group; on revise, the current manifest when omitted. Each member's execution_order is its list position, assigned on every write and refused as an input; a plan or research record created into the group joins as the last member, and `scope program reorder` moves them",
    "field.goal.title": "one-line goal name",
    "field.goal.summary": "what the goal achieves",
    "field.goal.goal_text": "the statement of intent",
    "field.goal.scope_text": "what the goal covers and excludes",
    "field.goal.assumptions": "the assumptions the goal rests on",
    "field.goal.acceptance_criteria": "the verifiable criteria that complete the goal",
    "field.goal.work_ids": "the ids of the plans, programs and research records the goal's work consists of, as an array; each must exist. On revise, the current list when omitted",
    "field.design_spec_path.help": "path to a specification manifest; omission inherits the revision binding and null clears it",
    "field.answer_optional.expected_record_revision_id": (
        "optional check against the owning record revision you read; omitted binds its current revision"
    ),
    "field.answer_optional.expected_content_hash": (
        "optional check against the question content hash you read; omitted binds its current content"
    ),
    "field.answer_required.answer": "nonblank answer text; the only required payload field",
    "field.answer_optional.answered_by": "owner, model, or joint; unrecorded when omitted",
    "field.answer_optional.decision": "approved or rejected, when the answer carries the owner's decision",
    "field.answer_optional.evidence_ref": (
        "optional source citation: path[:line[-line]] [@edition] [#pincite], for example "
        "work/decision.txt:12; edition is a commit or ISO timestamp and pincite is a hexadecimal hash; "
        "omit when no source citation is available"
    ),
    "field.answer_optional.turn_id": "the session turn the answer was given in, when known",
    "field.acceptance_criteria": "acceptance_criteria",
    "field.answer": "answer",
    "field.answered_by": "answered_by",
    "field.assumptions": "assumptions",
    "field.authority_tier": "authority_tier",
    "field.decision": "decision",
    "field.doctrine_ids": "doctrine_ids",
    "field.executor": "executor",
    "field.expected_content_hash": "expected_content_hash",
    "field.goal_text": "goal_text",
    "field.license": "license",
    "field.plan_id": "plan_id",
    "field.plan_ids": "plan_ids",
    "field.record_id": "record_id",
    "field.retrieved_at": "retrieved_at",
    "field.scope_text": "scope_text",
    "field.supersede_reason": "supersede_reason",
    "field.supersedes": "supersedes",
    "field.tasks": "tasks",
    "field.turn_id": "turn_id",
    "field.url_or_repository": "url_or_repository",
    "field.version_or_commit": "version_or_commit",
    "field.work_ids": "work_ids",
}
