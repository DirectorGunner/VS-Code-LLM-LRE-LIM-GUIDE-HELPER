"""Improve family CLI input contracts."""

from __future__ import annotations

from kaizen_components.savmi.input_fields import (
    _ANNOTATION_OPTIONAL,
    _ANNOTATION_REQUIRED,
)
from kaizen_components.savmi.input_types import (
    Field,
    LeafInputs,
)

_CONTRACT: Field = ("contract", "field.contract.help")


_VERDICT: Field = ("verdict", "field.verdict.help")


_PRIORITY: Field = ("priority", "field.priority.help")


_RETROSPECTIVE_OPTIONAL: tuple[Field, ...] = (("hypotheses", "field.retrospective.hypotheses"), ("proposed_changes", "field.retrospective.proposed_changes"))


LEAF_INPUTS: dict[tuple[str, str, str], LeafInputs] = {
    ('improve', 'blocker_eval', 'create'): LeafInputs(required=(('blocker_id', 'evidence.field.blocker_id'),
        ('expected_event_id', 'evidence.field.expected_event_id'), ('task_revision_id',
        'evidence.field.task_revision_id'), ('question', 'evidence.field.question'), ('method',
        'evidence.field.method'), ('subjects', 'evidence.field.subjects'), ('observations',
        'evidence.field.observations'), ('findings', 'evidence.field.findings'), ('evidence',
        'evidence.field.evidence')), optional=(('limitations', 'evidence.field.limitations'),
        ('previous_evaluation_id', 'evidence.field.previous_evaluation_id'))),
    ('improve', 'lab_case', 'create'): LeafInputs(required=(('title', 'evidence.field.title'), ('summary',
        'evidence.field.summary')), optional=( ('body', 'evidence.field.body'), ('category',
        'evidence.field.category'), ('scope', 'evidence.field.scope'), ('status', 'evidence.field.status'), ('path',
        'evidence.field.path'), ('expected_json', 'evidence.field.expected_json'))),
    ('improve', 'annotation', 'add'): LeafInputs(required=(*_ANNOTATION_REQUIRED,), optional=(*_ANNOTATION_OPTIONAL, ("replaces_annotation_id", "field.annotation.replaces_annotation_id"))),
    ('improve', 'annotation', 'revise'): LeafInputs(required=(*_ANNOTATION_REQUIRED,), optional=(*_ANNOTATION_OPTIONAL,)),
    ('improve', 'lab', 'propose'): LeafInputs(required=(_CONTRACT, ("title", "input.improve.lab.propose.title"), ("summary", "input.improve.lab.propose.summary")),
        optional=(("body", "input.improve.lab.propose.body"),)),
    ('improve', 'lab', 'run'): LeafInputs(required=(_CONTRACT,), optional=(("category", "input.improve.lab.run.category"), ("limit", "input.improve.lab.run.limit"))),
    ('improve', 'lab', 'record'): LeafInputs(required=(("id", "input.improve.lab.record.id"), _VERDICT, _PRIORITY)),
    ('improve', 'retrospective', 'create'): LeafInputs(required=(("anchor", "field.retrospective.anchor"), ("notes", "field.retrospective.notes")), optional=_RETROSPECTIVE_OPTIONAL),
    ('improve', 'retrospective', 'revise'): LeafInputs(required=(("notes", "field.retrospective.notes"),), optional=_RETROSPECTIVE_OPTIONAL),
    ('improve', 'retrospective', 'purge'): LeafInputs(required=(("retrospective_ids", "input.improve.retrospective.purge.retrospective_ids"),)),
}
