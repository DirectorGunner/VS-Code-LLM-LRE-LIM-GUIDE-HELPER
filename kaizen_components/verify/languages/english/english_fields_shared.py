# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English payload field names of the verify family and the description shared by every leaf that takes them."""

from __future__ import annotations

# Field names, shared descriptions, and leaf-specific descriptions.
PACK: dict[str, str] = {
    "field.conclusion": "conclusion",
    "field.integrity": "integrity",
    "field.learning_id": "learning_id",
    "field.prompt": "prompt",
    "field.rejected_alternative": "rejected_alternative",
    "field.relocations": "relocations",
    "field.remedies": "remedies",
    "field.root_cause": "root_cause",
    "field.trace_id": "trace_id",
    'field.candidate_id': 'candidate_id',
    'field.object_sha256': 'object_sha256',
    'field.review': 'review',
}
