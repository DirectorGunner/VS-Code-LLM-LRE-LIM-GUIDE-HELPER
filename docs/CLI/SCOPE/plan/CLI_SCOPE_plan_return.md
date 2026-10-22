# kaizen.py scope plan return

[Area index and available verbs](CLI_SCOPE_plan.md).

Returns one plan by id with its body, tasks in order, current revision id and doctrine ids, shown as display ids or, with --permids, as permanent ids. Use when reading a plan's specification or its revision id before revising it or its tasks.

Usage: `kaizen.py scope plan return [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--id` | flag | ID of the record to read or change |
| `--permids` | flag | doctrine ids are permanent ids in place of display ids: the ids given on create and revise, and the ids shown on return |

Example: `kaizen.py scope plan return --id p_... --output_json`
