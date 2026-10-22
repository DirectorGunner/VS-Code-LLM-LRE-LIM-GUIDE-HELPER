# kaizen.py scope task revise

[Area index and available verbs](CLI_SCOPE_task.md).

Writes a task's next revision from a TASK_REVISION file in its plan's work folder and returns the task to ready, whatever its state; the plan then follows its tasks. Use when a task's text, action, target or destination must change, or completed work must be redone. With --batch it revises many tasks from one TASK_REVISION_<yyyyMMddHHmmss>.jsonl file directly in the work folder of the plan that holds every line's task, one request per line with its task_id, used once like a single request file.

The revision is read from TASK_REVISION_<yyyyMMddHHmmss>.json directly in the work folder of the task's plan; a file anywhere else is refused, and each name is used once per plan. `revise` writes the task's next revision and returns the task to ready, whether it was ready, completed, or abandoned. Its plan keeps its own revision and becomes progressing when it was implemented, completed, or abandoned, and otherwise takes the state its tasks give, and the program above the plan follows.

Usage: `kaizen.py scope task revise [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `--id` | flag | ID of the record to read or change |
| `--batch` | flag | strict UTF-8 JSON Lines file of requests, one per line, each the payload one call takes with the record's id field; every line is checked before any is applied, each line is its own write, and the batch stops at the first refused line; refused together with --id, --input_json and --set |
| `expected_revision_id` | required field | the record's current revision id, read from this area's `return` verb. A stale value is refused rather than overwritten |
| `expected_plan_revision_id` | required field | the owning plan's current revision id, read from `scope plan return` |
| `title` | optional field | one-line task name |
| `summary` | optional field | what the task achieves |
| `body` | optional field | the task text |
| `action` | optional field | one of create, edit, move, read, query, run, delete: what the task does to its target. A delete is never destroyed: at completion the CLI moves the target into the plan folder's recycle/ with a sibling log, a folder target file by file before the emptied folder is removed, and only a human empties recycle/ |
| `target` | optional field | the file or folder the action applies to, or the script or command a run executes, in stored path form; free text for a query |
| `destination` | optional field | move only: where the target goes, in stored path form |
| `skill_bindings` | optional field | skill address entries, at most 32 of at most 512 JSON bytes each: objects with skill, path relative to the skill store, content_sha256, the 64 lowercase hex sha256 of the file or of its line span, and reason, plus optional line_start and line_end given together, and optional discovery_source, where the binding was found |

Example: `kaizen.py scope task revise --id t_... --input_json request.json --output_json`
