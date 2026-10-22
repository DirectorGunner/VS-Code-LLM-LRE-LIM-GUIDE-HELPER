# kaizen.py scope plan task_reorder

[Area index and available verbs](CLI_SCOPE_plan.md).

Moves ready tasks of a plan or research record after a named task or first, each task keeping its number. Use when tasks must run in a different order than they were created in.

Usage: `kaizen.py scope plan task_reorder [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `--id` | flag | ID of the record to read or change |
| `expected_revision_id` | required field | the record's current revision id, read from this area's `return` verb. A stale value is refused rather than overwritten |
| `task_ids` | required field | the ready tasks to move, each id once, in the order they are to run among themselves; `scope plan return` lists the plan's tasks in their current order |
| `after_task_id` | optional field | the task the moved tasks go after, a task of the plan not among task_ids; leave it out to move them first |

Example: `kaizen.py scope plan task_reorder --id p_... --input_json request.json --output_json`
