# kaizen.py manage provider_session separate

[Area index and available verbs](CLI_MANAGE_provider_session.md).

Previews, or with apply true and the preview's digest applies, the relocation of existing campaign memberships into separate campaign evidence. Use when campaign transcripts recorded as ordinary sessions must move into campaign-only evidence.

Usage: `kaizen.py manage provider_session separate [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `apply` | optional field | boolean; false or omitted previews, true relocates registered campaign sources and their complete evidence |
| `preview_digest` | optional field | digest returned by a current preview; required when apply is true |

Example: `kaizen.py manage provider_session separate --input_json separation.json --output_json`
