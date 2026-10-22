# kaizen.py scope plan draft_insert

[Area index and available verbs](CLI_SCOPE_plan.md).

Adds one task line to a draft placed after another line's key, a task of the plan, or first. Use when the task must run at a set place rather than after the line before it.

Usage: `kaizen.py scope plan draft_insert [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--id` | flag | ID of the record to read or change |
| `--set` | flag | repeatable key=value pair, declared only by effect leaves whose payload is scalar-only and all-string; mutually exclusive with --input_json |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `title` | required field | one-line task name |
| `summary` | required field | what the task achieves |
| `action` | required field | one of create, edit, move, read, query, run, delete: what the task does to its target. A delete is never destroyed: at completion the CLI moves the target into the plan folder's recycle/ with a sibling log, a folder target file by file before the emptied folder is removed, and only a human empties recycle/ |
| `target` | required field | the file or folder the action applies to, or the script or command a run executes, in stored path form; free text for a query |
| `after` | required field | where the line goes: the key of another line, a task id of the plan, or first |
| `body` | optional field | the task text |
| `destination` | optional field | move only: where the target goes, in stored path form |
| `key` | optional field | the line's key, d followed by a number; the tool assigns the next one when it is left out |

Example: `kaizen.py scope plan draft_insert --id <wa_... or p_...> --input_json request.json --output_json`
