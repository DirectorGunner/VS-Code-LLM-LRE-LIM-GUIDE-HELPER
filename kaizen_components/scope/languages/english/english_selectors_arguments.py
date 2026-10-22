# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English words of the scope family's arguments: each flag token and the help line it carries."""

from __future__ import annotations

# Flag tokens and their help lines.
PACK: dict[str, str] = {
    "flag.doctrine_ids": "--doctrine_ids",
    "flag.doctrine_ids.help": (
        "comma-separated display ids of the published rules and definitions the record follows, such as "
        "KAI-001,EXT-001,DIC-001, or permanent ids with --permids; with --id it replaces the record's list "
        "without a JSON file, and it is refused together with --input_json"
    ),
    "flag.initialize": "--initialize",
    "flag.initialize.help": (
        "three or four lowercase words joined by underscores, at most 35 characters, naming the plan; allocates "
        "work/<yyyyMMddHHmm>_<words>/ under the project data root, records the allocation, and answers the "
        "PLAN_INITIALIZE.json and TASKLIST.json paths to write; refused together with --input_json"
    ),
    "flag.outputfile": "--outputfile",
    "flag.outputfile.help": (
        "takes two values: a positive decimal count and current|oldest; save at most that many open questions "
        "as a Markdown file in KAIZEN/generation/reports without prompting"
    ),
    "flag.id.question.search.help": "exact goal, program, plan or research id; the questions asked of that record are listed",
    "flag.id.answer.search.help": "exact goal, program, plan or research id; the answered questions of that record are listed",
    "flag.yt": "-yt",
    "flag.yt.help": "YouTube video id or watch URL; its English caption tracks land under generation/transcriptor/YT_transcripts/<channel>/<title>_<video-id>/",
}
