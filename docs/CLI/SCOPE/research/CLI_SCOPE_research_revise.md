# kaizen.py scope research revise

[Area index and available verbs](CLI_SCOPE_research.md).

Revises a research record from a PLAN_REVISION file, or its whole task list from a TASKLIST_REVISION file, in its work folder, or replaces its doctrine ids with --doctrine_ids. Use when the research's text, group, bindings, design specification, rules followed or task list must change.

A revision is read from a file directly in the record's own work folder, named by what it changes. PLAN_REVISION_<yyyyMMddHHmmss>.json revises the record. TASKLIST_REVISION_<yyyyMMddHHmmss>.json revises the task list in one call: an entry naming an existing task id keeps or revises that task, an entry without an id adds a task, a ready task left out is deleted, and the list order is the new task order. Each name is used once per record; the time stamp, in UTC with seconds, makes the next one.

A record created before work folders were recorded has no work_path, and its first revision file is PLAN_BIND_<yyyyMMddHHmmss>.json, placed directly in any work folder and holding expected_revision_id and work_path; work_path names the folder recorded, once.

To change the rules and definitions the research record follows, supply doctrine_ids in the JSON file beside expected_revision_id, or pass --id with --doctrine_ids, for example --doctrine_ids KAI-001,EXT-001, and no JSON file. The flag form replaces the list on the research record's current revision and changes nothing else. The two forms cannot be combined. The list given replaces the stored list, an empty list is refused, and a research record with no stored list keeps none until a revision names one. Add --permids to give permanent ids in place of display ids.

Usage: `kaizen.py scope research revise [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `--id` | flag | ID of the record to read or change |
| `--doctrine_ids` | flag | comma-separated display ids of the published rules and definitions the record follows, such as KAI-001,EXT-001,DIC-001, or permanent ids with --permids; with --id it replaces the record's list without a JSON file, and it is refused together with --input_json |
| `--permids` | flag | doctrine ids are permanent ids in place of display ids: the ids given on create and revise, and the ids shown on return |
| `expected_revision_id` | required field | the record's current revision id, read from this area's `return` verb. A stale value is refused rather than overwritten |
| `title` | optional field | one-line research name |
| `summary` | optional field | what the research establishes |
| `body` | optional field | the research text: the part of the specification it defines, its questions, sources and intake, and any test or trial edits it carries |
| `plan_group_id` | optional field | the group this research record belongs to. A group holds one program, admitted when the group's second plan or research record is created, and the group's records are its members |
| `executor` | optional field | owner\|model\|either; unassigned when omitted. Accepted values: owner \| model \| either. |
| `doctrine_ids` | optional field | the published rules and definitions the record's work follows, as an array of display ids such as KAI-001, or of permanent ids with --permids. Each must be published. At least one is required to create the record. On revise, the current list when omitted, and an empty list is refused |
| `skill_bindings` | optional field | skill address entries, at most 32 of at most 512 JSON bytes each: objects with skill, path relative to the skill store, content_sha256, the 64 lowercase hex sha256 of the file or of its line span, and reason, plus optional line_start and line_end given together, and optional discovery_source, where the binding was found |
| `design_spec_path` | optional field | path to a specification manifest; omission inherits the revision binding and null clears it |
| `tasks` | optional field | the record's tasks, which run in list order, read from TASKLIST.json beside PLAN_INITIALIZE.json at creation, or from a TASKLIST_REVISION_<yyyyMMddHHmmss>.json file at revision, where an entry naming an existing task id revises that task; at least one task, each an object with title, summary, action, target, optional body, and destination for a move |
| `work_path` | optional field | the record's work folder as work/<folder name>, accepted once from a PLAN_BIND_<yyyyMMddHHmmss>.json file placed directly in any work folder, while the record has none |

Example: `kaizen.py scope research revise --id p_... --input_json request.json --output_json`
