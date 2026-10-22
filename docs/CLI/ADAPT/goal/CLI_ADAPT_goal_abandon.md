# kaizen.py adapt goal abandon

[Area index and available verbs](CLI_ADAPT_goal.md).

Abandons a goal alone, with the reason; nothing under the goal is abandoned with it. Use when the owner drops the goal or it can no longer be met.

Usage: `kaizen.py adapt goal abandon [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `--id` | flag | ID of the record to read or change |
| `expected_revision_id` | required field | the record's current revision id, read from this area's `return` verb. A stale value is refused rather than overwritten |
| `reason` | required field | why the record is abandoned; recorded with the transition |

Example: `kaizen.py adapt goal abandon --id g_... --input_json request.json --output_json`
