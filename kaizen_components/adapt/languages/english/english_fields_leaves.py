# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English descriptions each adapt leaf gives its own payload fields."""

from __future__ import annotations

# Field names, shared descriptions, and leaf-specific descriptions.
PACK: dict[str, str] = {
    "input.adapt.blocker.create.task_revision_id": "the task revision the blocker stands on",
    "input.adapt.blocker.create.category": "decision|approval|guidance|dependency|terminal_failure",
    "input.adapt.blocker.create.title": "one-line blocker name",
    "input.adapt.blocker.create.summary": "what blocks the work",
    "input.adapt.blocker.create.body": "detail beyond the summary",
    "input.adapt.learning.create.title": "one-line LEARNING name",
    "input.adapt.learning.create.summary": "the observed AI model performance problem in one paragraph",
    "input.adapt.learning.create.body": "detail beyond the summary",
    "input.adapt.learning.create.surfaced_by_command": "the command whose run surfaced the problem; write-once evidence",
    "input.adapt.learning.create.exit_code": "that command's exit code, as an integer; write-once evidence",
    "input.adapt.learning.create.error_excerpt": "the error text, within the configured character limit; write-once evidence",
    "input.adapt.learning.create.repro": "the steps that reproduce the problem; write-once evidence",
    "input.adapt.learning.create.evidence_paths": "repository paths of files holding the evidence, such as a full log, as an array; each is read, hashed and recorded; write-once evidence",
    "input.adapt.program.checkpoint.expected_checkpoint_id": "the checkpoint the caller last observed, or explicit JSON null before the first one",
    "input.adapt.program.checkpoint.resume_context": "the resume note: what a returning session needs to know first, at most 8192 UTF-8 bytes",
    "input.adapt.program.discover.plan_group_id": "the plan group whose plan and research records and program to list",
}
