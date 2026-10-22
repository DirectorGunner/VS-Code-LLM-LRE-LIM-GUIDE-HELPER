# kaizen.py adapt goal implement

[Area index and available verbs](CLI_ADAPT_goal.md).

Records that every record a goal lists is completed or abandoned, moving the goal to implemented. Use when the last program, plan or research record the goal lists has finished.

Usage: `kaizen.py adapt goal implement [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `--id` | flag | ID of the record to read or change |
| `expected_revision_id` | required field | the record's current revision id, read from this area's `return` verb. A stale value is refused rather than overwritten |

Example: `kaizen.py adapt goal implement --id g_... --input_json request.json --output_json`
