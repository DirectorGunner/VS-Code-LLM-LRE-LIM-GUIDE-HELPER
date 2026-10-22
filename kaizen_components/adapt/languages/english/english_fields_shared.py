# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English payload field names of the adapt family and the description shared by every leaf that takes them."""

from __future__ import annotations

# Field names, shared descriptions, and leaf-specific descriptions.
PACK: dict[str, str] = {
    "field.reason": "reason",
    "field.reason.help": "why the record is abandoned; recorded with the transition",
    "field.blocker.expected_state": "open|resolved|superseded; the state the blocker is expected to be in",
    "field.blocker.expected_event_id": "the newest blocker event the caller has seen; a newer event refuses the transition",
    "field.blocker.summary": "why the transition happens",
    "field.learning.status": "active|superseded",
    "field.learning.summary": "the replacement summary",
    "field.learning.body": "the replacement body",
    "field.learning.category": "code-error|test-failure|build-packaging|tooling|performance|data-integrity|ux|behavior|process-workflow|doc-drift|environment|security|agent-conduct|external; behavior when omitted",
    "field.learning.priority": "low|normal|high|critical: how urgent the problem is; normal when omitted",
    "field.delegation.task_ids": "optional nonempty subset of tasks belonging to the selected plan or research record",
    "field.delegation.title": "required one-line packet name",
    "field.delegation.body": "required assignment or result text; the final stored body must fit delegation.body_character_limit",
    "field.delegation.payload_json": "optional caller metadata object; generated delegation field names are reserved",
    "field.delegation.summary": "the packet summary",
    "field.at_seconds": "at_seconds",
    "field.offset": "offset",
    "field.question_id": "question_id",
    "field.rationale": "rationale",
    "field.relation": "relation",
    "field.statement": "statement",
    "field.text": "text",
    "field.unit_keys": "unit_keys",
    "field.error_excerpt": "error_excerpt",
    "field.exit_code": "exit_code",
    "field.expected_checkpoint_id": "expected_checkpoint_id",
    "field.expected_state": "expected_state",
    "field.payload_json": "payload_json",
    "field.repro": "repro",
    "field.resume_context": "resume_context",
    "field.surfaced_by_command": "surfaced_by_command",
    'field.evaluation_id': 'evaluation_id',
}
