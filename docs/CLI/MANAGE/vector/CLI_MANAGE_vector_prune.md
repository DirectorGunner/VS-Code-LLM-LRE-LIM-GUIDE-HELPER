# kaizen.py manage vector prune

[Area index and available verbs](CLI_MANAGE_vector.md).

Removes one inactive vector profile's embedding and status rows; the active profile is refused. Use when a superseded embedding profile's vectors are no longer needed.

Usage: `kaizen.py manage vector prune [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `profile_id` | required field | the profile whose embedding and status rows are removed, as the build block of `manage vector search` or a denial's known_profiles names it; the active profile is refused |

Example: `kaizen.py manage vector prune --input_json request.json --output_json`
