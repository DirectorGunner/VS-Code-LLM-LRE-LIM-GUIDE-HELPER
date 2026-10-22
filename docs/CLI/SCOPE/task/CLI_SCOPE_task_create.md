# kaizen.py scope task create

[Area index and available verbs](CLI_SCOPE_task.md).

Adds one task to the end of a plan or research record from a TASK_CREATE file in its work folder: title, summary, action, target, and destination for a move. Use when a plan needs work it does not yet list, before that work is done.

The task is read from TASK_CREATE_<yyyyMMddHHmmss>.json directly in the work folder of the plan it names; a file anywhere else is refused, and each name is used once per plan. The task joins the end of the task list and carries title, summary, action, and target, with destination for a move.

Usage: `kaizen.py scope task create [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `plan_id` | required field | the plan that will own the task |
| `expected_plan_revision_id` | required field | the owning plan's current revision id, read from `scope plan return` |
| `title` | required field | one-line task name |
| `summary` | required field | what the task achieves |
| `body` | optional field | the task text |
| `action` | optional field | one of create, edit, move, read, query, run, delete: what the task does to its target. A delete is never destroyed: at completion the CLI moves the target into the plan folder's recycle/ with a sibling log, a folder target file by file before the emptied folder is removed, and only a human empties recycle/ |
| `target` | optional field | the file or folder the action applies to, or the script or command a run executes, in stored path form; free text for a query |
| `destination` | optional field | move only: where the target goes, in stored path form |
| `skill_bindings` | optional field | skill address entries, at most 32 of at most 512 JSON bytes each: objects with skill, path relative to the skill store, content_sha256, the 64 lowercase hex sha256 of the file or of its line span, and reason, plus optional line_start and line_end given together, and optional discovery_source, where the binding was found |

Example: `kaizen.py scope task create --input_json request.json --output_json`
