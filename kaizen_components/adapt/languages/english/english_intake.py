# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English guidance of the adapt family for structured intake and authored source selections."""

PACK: dict[str, str] = {
    "intake.field.offset": (
        "nonnegative integer number of matching units to skip; default 0"
    ),
    "intake.field.limit": (
        "maximum returned units, integer 1..500; default 50"
    ),
    "intake.field.kind": (
        "caption|frame; omit to return both kinds"
    ),
    "intake.field.text": (
        "substring filter on source-unit text"
    ),
    "intake.field.at_seconds": (
        "finite nonnegative decimal string or number; caption start <= time < end, or exact declared frame "
        "time"
    ),
    "intake.field.statement": (
        "authored statement or proposed answer assessed against the selected source units"
    ),
    "intake.field.relation": (
        "support|contradiction|context; the author's assessment of how the units relate to the statement"
    ),
    "intake.field.rationale": (
        "explanation of the selected evidence's relationship to the statement"
    ),
    "intake.field.unit_keys": (
        "list of 1..100 distinct existing unit keys from this exact package generation"
    ),
    "intake.field.task_id": (
        "optional task belonging to the selected research record"
    ),
    "intake.field.question_id": (
        "optional question belonging to the selected research record"
    ),
}
