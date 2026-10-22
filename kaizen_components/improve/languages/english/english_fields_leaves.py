# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English descriptions each improve leaf gives its own payload fields."""

from __future__ import annotations

# Field names, shared descriptions, and leaf-specific descriptions.
PACK: dict[str, str] = {
    "input.improve.retrospective.purge.retrospective_ids": "the retrospectives to delete, as a nonempty list of ids; a named retrospective's replacement is named too",
    "input.improve.lab.propose.title": "one-line name for the candidate variant",
    "input.improve.lab.propose.summary": "what the variant changes",
    "input.improve.lab.propose.body": "the variant text the judge reads",
    "input.improve.lab.run.category": "judge only against lab cases carrying this category",
    "input.improve.lab.run.limit": "how many lab cases to judge against; the same cap as --limit, never both",
    "input.improve.lab.record.id": "the proposal this verdict decides, from `improve lab search`",
}
