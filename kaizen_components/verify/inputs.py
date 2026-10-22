"""Verify family CLI input contracts."""

from __future__ import annotations

from kaizen_components.savmi.input_fields import (
    _ANNOTATION_OPTIONAL,
    _ANNOTATION_REQUIRED,
    _STAGED,
)
from kaizen_components.savmi.input_types import (
    LeafInputs,
)

LEAF_INPUTS: dict[tuple[str, str, str], LeafInputs] = {
    ('verify', 'delegation', 'record'): LeafInputs(required=(('summary', 'evidence.field.summary'), ('review',
        'evidence.field.review')), optional=(('conclusion', 'evidence.field.conclusion'), ('body',
        'evidence.field.body'), ('findings', 'evidence.field.findings'), ('remedies', 'evidence.field.remedies'),
        ('evidence_paths', 'evidence.field.evidence_paths'))),
    ('verify', 'source', 'record'): LeafInputs(required=(('summary', 'evidence.field.summary'), ('candidate_id',
        'evidence.field.candidate_id'), ('object_sha256', 'evidence.field.object_sha256'), ('to_store_id',
        'evidence.field.to_store_id'), ('object_key', 'evidence.field.object_key')), optional=(('conclusion',
        'evidence.field.conclusion'), ('body', 'evidence.field.body'), ('findings', 'evidence.field.findings'),
        ('remedies', 'evidence.field.remedies'), ('evidence_paths', 'evidence.field.evidence_paths'))),
    ('verify', 'research', 'record'): LeafInputs(required=(('research_revision_id',
        'evidence.field.research_revision_id'), ('summary', 'evidence.field.summary')), optional=(('evidence',
        'evidence.field.research_evidence'),('conclusion', 'evidence.field.conclusion'), ('body',
        'evidence.field.body'), ('findings', 'evidence.field.findings'), ('remedies', 'evidence.field.remedies'),
        ('evidence_paths', 'evidence.field.evidence_paths'))),
    ('verify', 'delegation', 'check'): LeafInputs(optional=(("verification_id", "input.verify.delegation.check.verification_id"),)),
    ('verify', 'annotation', 'add'): LeafInputs(required=(*_ANNOTATION_REQUIRED,), optional=(*_ANNOTATION_OPTIONAL, ("replaces_annotation_id", "field.annotation.replaces_annotation_id"))),
    ('verify', 'annotation', 'revise'): LeafInputs(required=(*_ANNOTATION_REQUIRED,), optional=(*_ANNOTATION_OPTIONAL,)),
    ('verify', 'audit', 'lint'): LeafInputs(optional=(("path", "input.verify.audit.lint.path"), ("paths", "input.verify.audit.lint.paths"),
        ("relocations", "input.verify.audit.lint.relocations"))),
    ('verify', 'audit', 'contract_lint'): LeafInputs(optional=(("body", "input.verify.audit.contract_lint.body"), ("path", "input.verify.audit.contract_lint.path"))),
    ('verify', 'audit', 'pii_scan'): LeafInputs(optional=(("prompt", "input.verify.audit.pii_scan.prompt"), ("body", "input.verify.audit.pii_scan.body"),
        ("path", "input.verify.audit.pii_scan.path"), ("task_id", "input.verify.audit.pii_scan.task_id"), ("trace_id", "input.verify.audit.pii_scan.trace_id"),
        ("summary", "input.verify.audit.pii_scan.summary"))),
    ('verify', 'configuration', 'check'): LeafInputs(),
    ('verify', 'database', 'check'): LeafInputs(optional=(("integrity", "input.verify.database.check.integrity"),)),
    ('verify', 'learned', 'create'): LeafInputs(required=(("learning_id", "input.verify.learned.create.learning_id"),
        ("root_cause", "input.verify.learned.create.root_cause"), ("rejected_alternative", "input.verify.learned.create.rejected_alternative"),
        ("evidence_paths", "input.verify.learned.create.evidence_paths")), optional=(
        ("title", "input.verify.learned.create.title"), ("summary", "input.verify.learned.create.summary"), ("body", "input.verify.learned.create.body"))),
    ('verify', 'learned', 'trace'): LeafInputs(),
    ('verify', 'skill', 'check'): LeafInputs(),
    ('verify', 'source', 'check'): LeafInputs(required=(*_STAGED,)),
    ('verify', 'test', 'run'): LeafInputs(optional=(("target", "input.verify.test.run.target"),
                                                    ("targets", "input.verify.test.run.targets"))),
}
