# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English words of the adapt family's arguments: each flag token and the help line it carries."""

from __future__ import annotations

# Flag tokens and their help lines.
PACK: dict[str, str] = {
    "flag.set": "--set",
    "flag.set.help": "repeatable key=value pair, declared only by effect leaves whose payload is scalar-only and all-string; mutually exclusive with --input_json",
}
