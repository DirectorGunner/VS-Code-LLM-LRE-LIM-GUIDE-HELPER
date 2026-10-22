# kaizen.py adapt task return

[Area index and available verbs](CLI_ADAPT_task.md).

Returns one task by id with its action, target, body, state and current revision id. Use before doing or completing a task, to read exactly what it requires.

Usage: `kaizen.py adapt task return [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--id` | flag | ID of the record to read or change |

Example: `kaizen.py adapt task return --id t_... --output_json`
