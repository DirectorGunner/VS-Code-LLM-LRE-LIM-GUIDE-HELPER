# kaizen.py adapt task abandon

[Area index and available verbs](CLI_ADAPT_task.md).

Abandons one task with the reason, given its revision id and its plan's revision id. Use when a task's work is no longer needed or other tasks replace it.

Usage: `kaizen.py adapt task abandon [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `--id` | flag | ID of the record to read or change |
| `--set` | flag | repeatable key=value pair, declared only by effect leaves whose payload is scalar-only and all-string; mutually exclusive with --input_json |
| `--batch` | flag | strict UTF-8 JSON Lines file of requests, one per line, each the payload one call takes with the record's id field; every line is checked before any is applied, each line is its own write, and the batch stops at the first refused line; refused together with --id, --input_json and --set |
| `expected_revision_id` | required field | the record's current revision id, read from this area's `return` verb. A stale value is refused rather than overwritten |
| `expected_plan_revision_id` | required field | the owning plan's current revision id, read from `scope plan return` |
| `reason` | required field | why the record is abandoned; recorded with the transition |

Example: `kaizen.py adapt task abandon --id t_... --input_json request.json --output_json`
