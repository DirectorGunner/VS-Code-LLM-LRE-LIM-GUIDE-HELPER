# kaizen.py adapt plan return

[Area index and available verbs](CLI_ADAPT_plan.md).

Returns one plan by id with its state, current revision id, tasks and doctrine ids, shown as display ids or, with --permids, as permanent ids. Use when the full plan is needed, or its revision id before completing a task or revising the plan.

Usage: `kaizen.py adapt plan return [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--id` | flag | ID of the record to read or change |
| `--permids` | flag | doctrine ids are permanent ids in place of display ids: the ids given on create and revise, and the ids shown on return |

Example: `kaizen.py adapt plan return --id p_... --output_json`
