# kaizen.py adapt goal complete

[Area index and available verbs](CLI_ADAPT_goal.md).

Moves an implemented goal to completed, on the owner's recorded approval when the goal switch requires it. Use when every record the goal lists is finished and the goal's outcome is accepted.

Usage: `kaizen.py adapt goal complete [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `--id` | flag | ID of the record to read or change |
| `expected_revision_id` | required field | the record's current revision id, read from this area's `return` verb. A stale value is refused rather than overwritten |

Example: `kaizen.py adapt goal complete --id g_... --input_json request.json --output_json`
