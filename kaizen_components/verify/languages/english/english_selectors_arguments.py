# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English words of the verify family's arguments: each flag token and the help line it carries."""

from __future__ import annotations

# Flag tokens and their help lines.
PACK: dict[str, str] = {
    "flag.report": "--report",
    "flag.report.help": "write the whole answer to a report file under work/ whatever its length, and return the counts and its path",
    "flag.tokens": "--tokens",
    "flag.tokens.help": "with a path to check, also check the whole-file token bound. Needs the fixed audit tokenizer; without this flag that one bound is skipped and the result says so",
    "flag.limit.test.run.help": "most characters of the runner's output kept in output_tail; 4000 when omitted",
}
