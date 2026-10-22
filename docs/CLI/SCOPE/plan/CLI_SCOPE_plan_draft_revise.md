# kaizen.py scope plan draft_revise

[Area index and available verbs](CLI_SCOPE_plan.md).

Changes the named fields of one draft line by its key; an empty body or destination removes it. Use to correct a line before promoting.

Usage: `kaizen.py scope plan draft_revise [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--id` | flag | ID of the record to read or change |
| `--set` | flag | repeatable key=value pair, declared only by effect leaves whose payload is scalar-only and all-string; mutually exclusive with --input_json |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `key` | required field | the line's key, d followed by a number; the tool assigns the next one when it is left out |
| `title` | optional field | one-line task name |
| `summary` | optional field | what the task achieves |
| `body` | optional field | the task text |
| `action` | optional field | one of create, edit, move, read, query, run, delete: what the task does to its target. A delete is never destroyed: at completion the CLI moves the target into the plan folder's recycle/ with a sibling log, a folder target file by file before the emptied folder is removed, and only a human empties recycle/ |
| `target` | optional field | the file or folder the action applies to, or the script or command a run executes, in stored path form; free text for a query |
| `destination` | optional field | move only: where the target goes, in stored path form |

Example: `kaizen.py scope plan draft_revise --id <wa_... or p_...> --input_json request.json --output_json`
