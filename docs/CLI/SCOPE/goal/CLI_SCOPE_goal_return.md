# kaizen.py scope goal return

[Area index and available verbs](CLI_SCOPE_goal.md).

Returns one goal by id with its statement, scope, assumptions, acceptance criteria, listed work and current revision id. Use when the goal's exact intent or its revision id is needed.

Usage: `kaizen.py scope goal return [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--id` | flag | ID of the record to read or change |

Example: `kaizen.py scope goal return --id g_... --output_json`
