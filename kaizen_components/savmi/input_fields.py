"""Shared CLI input field declarations."""

from __future__ import annotations

from kaizen_components.savmi.input_types import (
    Field,
)

_EXPECTED: Field = ("expected_revision_id", "field.expected_revision_id.help")


_EXPECTED_PLAN: Field = ("expected_plan_revision_id", "field.expected_plan_revision_id.help")


_SKILL_BINDINGS: Field = ("skill_bindings", "field.skill_bindings.help")


_ANNOTATION_REQUIRED: tuple[Field, ...] = (("target_type", "field.annotation.target_type"), ("target_id", "field.annotation.target_id"), ("body", "field.annotation.body"))


_ANNOTATION_OPTIONAL: tuple[Field, ...] = (("owning_layer", "field.annotation.owning_layer"), ("line_start", "field.annotation.line_start"), ("line_end", "field.annotation.line_end"))


_TASK_NAME: tuple[Field, ...] = (("title", "field.task.title"), ("summary", "field.task.summary"))


_TASK_TEXT: tuple[Field, ...] = (*_TASK_NAME, ("body", "field.task.body"))


_STAGED: tuple[Field, ...] = (("store_id", "field.staged.store_id"), ("object_key", "field.staged.object_key"), ("generation", "field.staged.generation"))
