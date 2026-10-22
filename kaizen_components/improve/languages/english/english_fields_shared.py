# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English payload field names of the improve family and the description shared by every leaf that takes them."""

from __future__ import annotations

# Field names, shared descriptions, and leaf-specific descriptions.
PACK: dict[str, str] = {
    "field.contract": "contract",
    "field.priority": "priority",
    "field.verdict": "verdict",
    "field.contract.help": "the task contract (the signature) this work serves",
    "field.verdict.help": "yes or no for the lab proposal decision",
    "field.priority.help": "low, normal, high, or critical: how urgent acting on the verdict is",
    "field.retrospective.anchor": "the record the retrospective is about",
    "field.retrospective.notes": "what the retrospective has worked out so far",
    "field.retrospective.hypotheses": "a list of statements, each unverified and carrying no verdict; omit it while none are formed",
    "field.retrospective.proposed_changes": "a list of changes worth considering; omit it while none are formed",
    "field.anchor": "anchor",
    "field.expected_json": "expected_json",
    "field.hypotheses": "hypotheses",
    "field.id": "id",
    "field.notes": "notes",
    "field.proposed_changes": "proposed_changes",
    "field.retrospective_ids": "retrospective_ids",
    'field.blocker_id': 'blocker_id',
    'field.limitations': 'limitations',
    'field.method': 'method',
    'field.observations': 'observations',
    'field.previous_evaluation_id': 'previous_evaluation_id',
    'field.subjects': 'subjects',
}
