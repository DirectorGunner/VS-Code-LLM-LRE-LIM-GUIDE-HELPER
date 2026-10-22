# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English effect sentences of the adapt family that override the default store effect."""

from __future__ import annotations

# Effect overrides.
PACK: dict[str, str] = {
    "effect.plan.abandon": "move the plan to abandoned with the reason, abandoning every ready task of its current revision and stamping each with the plan's id; a revision of the plan returns them to ready",
    "effect.research.abandon": "move the research record to abandoned with the reason, abandoning every ready task of its current revision and stamping each with the record's id; a revision of the record returns them to ready",
    "effect.program.abandon": "move the program to abandoned with the reason, abandoning every ready or progressing member and each such member's ready tasks and stamping each with the program's id; a revision of the program returns the stamped tasks to ready and each stamped member to the state its tasks give. A member or task abandoned earlier keeps its own reason",
}
