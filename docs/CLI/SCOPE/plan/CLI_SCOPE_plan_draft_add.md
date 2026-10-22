# kaizen.py scope plan draft_add

[Area index and available verbs](CLI_SCOPE_plan.md).

Appends one task line to a draft: title, summary, action and target, with body, destination and key optional. Every answer ends with the draft's task count, problem count and the line of the next problem. Use to build a plan's task list, or tasks to insert, one line at a time.

A draft is DRAFT.jsonl in a work folder, one task per line, and anything may write it: these verbs, a hand edit or a script. --id names the folder: the allocation id `scope plan create --initialize` answered, for a new plan, or a plan id, for tasks to insert into that plan. Each line holds a task's title, summary, body, action, target and destination, its key, which the tool assigns when a line has none, and after: the key of another line, a task id of the plan, or first. A line without after follows the line before it, and the first line of the file goes to the end of the plan.

Usage: `kaizen.py scope plan draft_add [flags]`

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
| `body` | optional field | the task text |
| `destination` | optional field | move only: where the target goes, in stored path form |
| `key` | optional field | the line's key, d followed by a number; the tool assigns the next one when it is left out |

Example: `kaizen.py scope plan draft_add --id <wa_... or p_...> --input_json request.json --output_json`
