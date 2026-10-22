# kaizen.py adapt task complete

[Area index and available verbs](CLI_ADAPT_task.md).

Completes one task after checking its declared action against the file system: a created target exists, an edited target's hash changed, a moved target sits at its destination, and a delete target first moves into the plan folder's recycle/. Use right after doing a task's work, with its revision id and its plan's revision id.

Completion checks the task's declared action against the file system: a create target must exist, an edit target must exist with a changed hash, and a move target must be gone with its destination carrying its hash. For a delete task it first moves the target into the plan folder's recycle/ with a log. On completion of a create, edit, or move task, the baselines of later ready tasks on the same file are refreshed to the file as it now stands.

A run task whose target is a test module file under tests/ completes only once `verify test run` has recorded a run of that module since the task was created. A run task whose target is any other code file lint audits, kaizen.py aside, completes only once `verify audit lint` has recorded that file as it stands, checked since the task was created and with no finding.

Invoking from $KAIZEN or beneath it also allows external delete targets, recycled into the owning plan's Kaizen work folder. Project invocations require targets inside their project or data root. Protected roots, data stores, links and recycle contents remain excluded.

Usage: `kaizen.py adapt task complete [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `--id` | flag | ID of the record to read or change |
| `--set` | flag | repeatable key=value pair, declared only by effect leaves whose payload is scalar-only and all-string; mutually exclusive with --input_json |
| `--batch` | flag | strict UTF-8 JSON Lines file of requests, one per line, each the payload one call takes with the record's id field; every line is checked before any is applied, each line is its own write, and the batch stops at the first refused line; refused together with --id, --input_json and --set |
| `expected_revision_id` | required field | the record's current revision id, read from this area's `return` verb. A stale value is refused rather than overwritten |
| `expected_plan_revision_id` | required field | the owning plan's current revision id, read from `scope plan return` |

Example: `kaizen.py adapt task complete --id t_... --input_json request.json --output_json`
