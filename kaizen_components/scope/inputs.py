"""Scope family CLI input contracts."""

from __future__ import annotations

from kaizen_components.savmi.input_fields import (
    _ANNOTATION_OPTIONAL,
    _ANNOTATION_REQUIRED,
    _EXPECTED,
    _EXPECTED_PLAN,
    _SKILL_BINDINGS,
    _TASK_NAME,
    _TASK_TEXT,
)
from kaizen_components.savmi.input_types import (
    Field,
    LeafInputs,
)

_EXPECTED_RECORD: Field = ("expected_record_revision_id", "field.expected_record_revision_id.help")


_DESIGN_SPEC: Field = ("design_spec_path", "field.design_spec_path.help")


_TASK_ACTION: tuple[Field, ...] = (("action", "field.task.action"), ("target", "field.task.target"),
    ("destination", "field.task.destination"))


# A draft line holds a task's fields with its key and its anchor; the draft verbs take them one line at a time.
_DRAFT_KEY: Field = ("key", "field.draft.key")


_DRAFT_AFTER: Field = ("after", "field.draft.after")


_DRAFT_TASK: tuple[Field, ...] = (*_TASK_NAME, ("action", "field.task.action"), ("target", "field.task.target"))


_DRAFT_OPTIONAL: tuple[Field, ...] = (("body", "field.task.body"), ("destination", "field.task.destination"), _DRAFT_KEY)


_GOAL_TEXT: tuple[Field, ...] = (("title", "field.goal.title"), ("summary", "field.goal.summary"), ("goal_text", "field.goal.goal_text"))


_GOAL_OPTIONAL: tuple[Field, ...] = (("scope_text", "field.goal.scope_text"), ("assumptions", "field.goal.assumptions"), ("acceptance_criteria", "field.goal.acceptance_criteria"),
    ("work_ids", "field.goal.work_ids"))


_PLAN_NAME: tuple[Field, ...] = (("title", "field.plan.title"), ("summary", "field.plan.summary"))


_PLAN_TEXT: tuple[Field, ...] = (*_PLAN_NAME, ("body", "field.plan.body"))


_DOCTRINE_IDS: Field = ("doctrine_ids", "field.record.doctrine_ids")


_PLAN_OPTIONAL: tuple[Field, ...] = (*_PLAN_TEXT, ("plan_group_id", "field.plan.plan_group_id"), ("executor", "field.record.executor"), _DOCTRINE_IDS, _SKILL_BINDINGS, _DESIGN_SPEC)


_RESEARCH_NAME: tuple[Field, ...] = (("title", "field.research.title"), ("summary", "field.research.summary"))


_RESEARCH_TEXT: tuple[Field, ...] = (*_RESEARCH_NAME, ("body", "field.research.body"))


_RESEARCH_OPTIONAL: tuple[Field, ...] = (*_RESEARCH_TEXT, ("plan_group_id", "field.research.plan_group_id"), ("executor", "field.record.executor"), _DOCTRINE_IDS, _SKILL_BINDINGS, _DESIGN_SPEC)


_PROGRAM_NAME: tuple[Field, ...] = (("title", "field.program.title"), ("summary", "field.program.summary"))


_PROGRAM_TEXT: tuple[Field, ...] = (*_PROGRAM_NAME, ("body", "field.program.body"))


_PROGRAM_MEMBERS: Field = ("members", "field.program.members")


_ANSWER_REQUIRED: tuple[Field, ...] = (("answer", "field.answer_required.answer"),)


_ANSWER_OPTIONAL: tuple[Field, ...] = (
    ("expected_record_revision_id", "field.answer_optional.expected_record_revision_id"),
    ("expected_content_hash", "field.answer_optional.expected_content_hash"),
    ("answered_by", "field.answer_optional.answered_by"),
    ("decision", "field.answer_optional.decision"),
    ("evidence_ref", "field.answer_optional.evidence_ref"),
    ("turn_id", "field.answer_optional.turn_id"),
)


LEAF_INPUTS: dict[tuple[str, str, str], LeafInputs] = {
    ('scope', 'annotation', 'add'): LeafInputs(required=(*_ANNOTATION_REQUIRED,), optional=(*_ANNOTATION_OPTIONAL, ("replaces_annotation_id", "field.annotation.replaces_annotation_id"))),
    ('scope', 'annotation', 'revise'): LeafInputs(required=(*_ANNOTATION_REQUIRED,), optional=(*_ANNOTATION_OPTIONAL,)),
    ('scope', 'answer', 'create'): LeafInputs(required=(*_ANSWER_REQUIRED,), optional=(*_ANSWER_OPTIONAL,)),
    ('scope', 'answer', 'revise'): LeafInputs(required=(*_ANSWER_REQUIRED,), optional=(*_ANSWER_OPTIONAL,)),
    ('scope', 'goal', 'create'): LeafInputs(required=(*_GOAL_TEXT,), optional=(*_GOAL_OPTIONAL,)),
    ('scope', 'goal', 'revise'): LeafInputs(required=(_EXPECTED,), optional=(*_GOAL_TEXT, *_GOAL_OPTIONAL)),
    ('scope', 'plan', 'create'): LeafInputs(required=(*_PLAN_NAME, _DOCTRINE_IDS), optional=(("body", "field.plan.body"), ("plan_group_id", "field.plan.plan_group_id"),
        ("executor", "field.record.executor"), _SKILL_BINDINGS, _DESIGN_SPEC)),
    ('scope', 'plan', 'revise'): LeafInputs(required=(_EXPECTED,), optional=(*_PLAN_OPTIONAL, ("tasks", "field.plan.tasks"),
        ("work_path", "field.plan.work_path"))),
    ('scope', 'plan', 'task_reorder'): LeafInputs(required=(_EXPECTED, ("task_ids", "input.scope.plan.task_reorder.task_ids")),
        optional=(("after_task_id", "input.scope.plan.task_reorder.after_task_id"),)),
    ('scope', 'research', 'create'): LeafInputs(required=(*_RESEARCH_NAME, _DOCTRINE_IDS), optional=(("body", "field.research.body"), ("plan_group_id", "field.research.plan_group_id"),
        ("executor", "field.record.executor"), _SKILL_BINDINGS, _DESIGN_SPEC)),
    ('scope', 'research', 'revise'): LeafInputs(required=(_EXPECTED,), optional=(*_RESEARCH_OPTIONAL, ("tasks", "field.research.tasks"),
        ("work_path", "field.research.work_path"))),
    ('scope', 'program', 'create'): LeafInputs(required=(("plan_group_id", "input.scope.program.create.plan_group_id"), *_PROGRAM_NAME),
        optional=(("body", "field.program.body"), _PROGRAM_MEMBERS)),
    ('scope', 'program', 'revise'): LeafInputs(required=(_EXPECTED,), optional=(*_PROGRAM_TEXT, _PROGRAM_MEMBERS)),
    ('scope', 'program', 'reorder'): LeafInputs(required=(_EXPECTED, ("plan_ids", "input.scope.program.reorder.plan_ids"))),
    ('scope', 'question', 'ask'): LeafInputs(required=(_EXPECTED_RECORD, ("record_id", "input.scope.question.ask.record_id"), ("question", "input.scope.question.ask.question"))),
    ('scope', 'question', 'revise'): LeafInputs(required=(_EXPECTED_RECORD, ("expected_content_hash", "input.scope.question.revise.expected_content_hash")),
        optional=(("question", "input.scope.question.revise.question"), ("supersede_reason", "input.scope.question.revise.supersede_reason"))),
    ('scope', 'source', 'assess'): LeafInputs(required=(("source_id", "input.scope.source.assess.source_id"), ("authority_tier", "input.scope.source.assess.authority_tier"),
        ("url_or_repository", "input.scope.source.assess.url_or_repository"), ("summary", "input.scope.source.assess.summary")),
        optional=(("version_or_commit", "input.scope.source.assess.version_or_commit"), ("retrieved_at", "input.scope.source.assess.retrieved_at"),
        ("content_hash", "input.scope.source.assess.content_hash"), ("license", "input.scope.source.assess.license"), ("supersedes", "input.scope.source.assess.supersedes"),
        ("body", "input.scope.source.assess.body")), record_type="source_lock"),
    ('scope', 'task', 'create'): LeafInputs(required=(("plan_id", "input.scope.task.create.plan_id"), _EXPECTED_PLAN, *_TASK_NAME), optional=(("body", "field.task.body"), *_TASK_ACTION, _SKILL_BINDINGS)),
    ('scope', 'task', 'revise'): LeafInputs(required=(_EXPECTED, _EXPECTED_PLAN), optional=(*_TASK_TEXT, *_TASK_ACTION, _SKILL_BINDINGS)),
    ('scope', 'task', 'delete'): LeafInputs(required=(_EXPECTED_PLAN,)),
    ('scope', 'plan', 'draft_add'): LeafInputs(required=_DRAFT_TASK, optional=_DRAFT_OPTIONAL),
    ('scope', 'plan', 'draft_insert'): LeafInputs(required=(*_DRAFT_TASK, _DRAFT_AFTER), optional=_DRAFT_OPTIONAL),
    ('scope', 'plan', 'draft_revise'): LeafInputs(required=(_DRAFT_KEY,), optional=(*_TASK_TEXT, *_TASK_ACTION)),
    ('scope', 'plan', 'draft_remove'): LeafInputs(required=(_DRAFT_KEY,)),
    ('scope', 'plan', 'draft_move'): LeafInputs(required=(_DRAFT_KEY, _DRAFT_AFTER)),
    ('scope', 'plan', 'draft_promote'): LeafInputs(optional=(("approval", "field.draft.approval"),)),
}
