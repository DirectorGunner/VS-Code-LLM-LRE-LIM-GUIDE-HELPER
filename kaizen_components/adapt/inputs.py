"""Adapt family CLI input contracts."""

from __future__ import annotations

from kaizen_components.savmi.input_fields import (
    _ANNOTATION_OPTIONAL,
    _ANNOTATION_REQUIRED,
    _EXPECTED,
    _EXPECTED_PLAN,
    _SKILL_BINDINGS,
    _STAGED,
    _TASK_TEXT,
)
from kaizen_components.savmi.input_types import (
    Field,
    LeafInputs,
)

_REASON: Field = ("reason", "field.reason.help")


_BLOCKER_TRANSITION: tuple[Field, ...] = (("expected_state", "field.blocker.expected_state"), ("summary", "field.blocker.summary"))


_BLOCKER_OPTIONAL: tuple[Field, ...] = (("expected_event_id", "field.blocker.expected_event_id"),)


_LEARNING_TRIAGE: tuple[Field, ...] = (("category", "field.learning.category"), ("priority", "field.learning.priority"))


_LEARNING_EVIDENCE: tuple[Field, ...] = (("surfaced_by_command", "input.adapt.learning.create.surfaced_by_command"), ("exit_code", "input.adapt.learning.create.exit_code"),
    ("error_excerpt", "input.adapt.learning.create.error_excerpt"), ("repro", "input.adapt.learning.create.repro"),
    ("evidence_paths", "input.adapt.learning.create.evidence_paths"))


_LEARNING_REVISION: tuple[Field, ...] = (("status", "field.learning.status"), ("summary", "field.learning.summary"), ("body", "field.learning.body"), *_LEARNING_TRIAGE)


_DELEGATION_TEXT: tuple[Field, ...] = (("title", "field.delegation.title"), ("summary", "field.delegation.summary"), ("body", "field.delegation.body"))


_DELEGATION_METADATA: Field = ("payload_json", "field.delegation.payload_json")


LEAF_INPUTS: dict[tuple[str, str, str], LeafInputs] = {
    ('adapt', 'annotation', 'add'): LeafInputs(required=(*_ANNOTATION_REQUIRED,), optional=(*_ANNOTATION_OPTIONAL, ("replaces_annotation_id", "field.annotation.replaces_annotation_id"))),
    ('adapt', 'annotation', 'revise'): LeafInputs(required=(*_ANNOTATION_REQUIRED,), optional=(*_ANNOTATION_OPTIONAL,)),
    ('adapt', 'blocker', 'create'): LeafInputs(required=(("task_revision_id", "input.adapt.blocker.create.task_revision_id"), ("category", "input.adapt.blocker.create.category"),
        ("title", "input.adapt.blocker.create.title"), ("summary", "input.adapt.blocker.create.summary")), optional=(("body", "input.adapt.blocker.create.body"),)),
    ('adapt', 'blocker', 'resolve'): LeafInputs(required=(*_BLOCKER_TRANSITION,), optional=(*_BLOCKER_OPTIONAL, ("evaluation_id", "evidence.field.evaluation_id"))),
    ('adapt', 'blocker', 'reopen'): LeafInputs(required=(*_BLOCKER_TRANSITION,), optional=(*_BLOCKER_OPTIONAL,)),
    ('adapt', 'blocker', 'supersede'): LeafInputs(required=(*_BLOCKER_TRANSITION,), optional=(*_BLOCKER_OPTIONAL,)),
    ('adapt', 'delegation', 'prepare'): LeafInputs(required=_DELEGATION_TEXT, optional=(("task_ids", "field.delegation.task_ids"), _DELEGATION_METADATA)),
    ('adapt', 'delegation', 'accept'): LeafInputs(required=_DELEGATION_TEXT, optional=(_DELEGATION_METADATA,)),
    ('adapt', 'goal', 'implement'): LeafInputs(required=(_EXPECTED,)),
    ('adapt', 'goal', 'complete'): LeafInputs(required=(_EXPECTED,)),
    ('adapt', 'goal', 'abandon'): LeafInputs(required=(_EXPECTED, _REASON)),
    ('adapt', 'learning', 'create'): LeafInputs(required=(("title", "input.adapt.learning.create.title"), ("summary", "input.adapt.learning.create.summary"),
        ("body", "input.adapt.learning.create.body")), optional=(*_LEARNING_TRIAGE, *_LEARNING_EVIDENCE), record_type="learning"),
    ('adapt', 'learning', 'revise'): LeafInputs(optional=(*_LEARNING_REVISION,)),
    ('adapt', 'plan', 'complete'): LeafInputs(required=(_EXPECTED,)),
    ('adapt', 'plan', 'abandon'): LeafInputs(required=(_EXPECTED, _REASON)),
    ('adapt', 'research', 'complete'): LeafInputs(required=(_EXPECTED,)),
    ('adapt', 'research', 'abandon'): LeafInputs(required=(_EXPECTED, _REASON)),
    ('adapt', 'program', 'checkpoint'): LeafInputs(required=(("expected_checkpoint_id", "input.adapt.program.checkpoint.expected_checkpoint_id"),
        ("resume_context", "input.adapt.program.checkpoint.resume_context"))),
    ('adapt', 'program', 'discover'): LeafInputs(required=(("plan_group_id", "input.adapt.program.discover.plan_group_id"),)),
    ('adapt', 'program', 'complete'): LeafInputs(required=(_EXPECTED,)),
    ('adapt', 'program', 'abandon'): LeafInputs(required=(_EXPECTED, _REASON)),
    ('adapt', 'source', 'conform'): LeafInputs(required=(*_STAGED,), optional=(
        ('offset', 'intake.field.offset'), ('limit', 'intake.field.limit'), ('kind', 'intake.field.kind'),
        ('text', 'intake.field.text'), ('at_seconds', 'intake.field.at_seconds'))),
    ('adapt', 'source', 'submit'): LeafInputs(required=(*_STAGED,
        ('research_revision_id', 'evidence.field.research_revision_id'), ('statement', 'intake.field.statement'),
        ('relation', 'intake.field.relation'), ('rationale', 'intake.field.rationale'),
        ('unit_keys', 'intake.field.unit_keys')), optional=(('task_id', 'intake.field.task_id'),
        ('question_id', 'intake.field.question_id'))),
    ('adapt', 'task', 'complete'): LeafInputs(required=(_EXPECTED, _EXPECTED_PLAN)),
    ('adapt', 'task', 'abandon'): LeafInputs(required=(_EXPECTED, _EXPECTED_PLAN, _REASON)),
}
