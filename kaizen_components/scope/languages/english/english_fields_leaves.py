# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English descriptions each scope leaf gives its own payload fields."""

from __future__ import annotations

# Field names, shared descriptions, and leaf-specific descriptions.
PACK: dict[str, str] = {
    "input.scope.plan.task_reorder.task_ids": "the ready tasks to move, each id once, in the order they are to run among themselves; `scope plan return` lists the plan's tasks in their current order",
    "input.scope.plan.task_reorder.after_task_id": "the task the moved tasks go after, a task of the plan not among task_ids; leave it out to move them first",
    "input.scope.program.create.plan_group_id": "the plan group whose plan and research records this program orders. A group holds one program, and one is admitted automatically when the group's second plan or research record is created",
    "input.scope.program.reorder.plan_ids": "every member plan id of the program, each once, in the order the plans are to run; each keeps its pinned revision and takes its list position as execution_order. `scope program return` lists them in their current order",
    "input.scope.question.ask.record_id": "the goal, program, plan or research record this question concerns",
    "input.scope.question.ask.question": "the question text",
    "input.scope.question.revise.expected_content_hash": "the current question content hash",
    "input.scope.question.revise.question": "the new question text",
    "input.scope.question.revise.supersede_reason": "why the question is superseded; exclusive with question",
    "input.scope.source.assess.source_id": "the source's own identifier, stable across assessments",
    "input.scope.source.assess.authority_tier": "where the source sits in the evidence precedence: a standard or specification, official documentation, a maintained implementation, or design guidance",
    "input.scope.source.assess.url_or_repository": "where the source lives",
    "input.scope.source.assess.summary": "why the source is authoritative for the work",
    "input.scope.source.assess.version_or_commit": "the version or commit assessed",
    "input.scope.source.assess.retrieved_at": "when the source was retrieved",
    "input.scope.source.assess.content_hash": "sha256 of the retrieved bytes",
    "input.scope.source.assess.license": "the source's license",
    "input.scope.source.assess.supersedes": "the source id this assessment supersedes",
    "input.scope.source.assess.body": "assessment notes",
    "input.scope.task.create.plan_id": "the plan that will own the task",
}
