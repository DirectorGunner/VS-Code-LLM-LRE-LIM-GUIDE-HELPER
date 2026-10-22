# kaizen.py scope task return

[Area index and available verbs](CLI_SCOPE_task.md).

Returns one task by id with its action, target, body, state and current revision id. Use when revising a task or checking what it records.

Usage: `kaizen.py scope task return [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--id` | flag | ID of the record to read or change |

Example: `kaizen.py scope task return --id t_... --output_json`
