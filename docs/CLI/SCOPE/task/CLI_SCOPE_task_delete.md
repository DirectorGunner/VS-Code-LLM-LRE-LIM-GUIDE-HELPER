# kaizen.py scope task delete

[Area index and available verbs](CLI_SCOPE_task.md).

Removes a task that is neither completed nor abandoned from its plan, guarded by the plan's current revision id. Use when a ready task was created in error; a task whose work is no longer needed is abandoned with `adapt task abandon` instead.

Usage: `kaizen.py scope task delete [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `--id` | flag | ID of the record to read or change |
| `expected_plan_revision_id` | required field | the owning plan's current revision id, read from `scope plan return` |

Example: `kaizen.py scope task delete --id t_... --input_json request.json --output_json`
