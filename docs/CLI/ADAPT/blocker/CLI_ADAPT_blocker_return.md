# kaizen.py adapt blocker return

[Area index and available verbs](CLI_ADAPT_blocker.md).

Returns one blocker by id with its task, category, state and events. Use when a search row, a situation report or a task names a blocker and its detail is needed.

Usage: `kaizen.py adapt blocker return [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--id` | flag | ID of the record to read or change |

Example: `kaizen.py adapt blocker return --id blk_... --output_json`
