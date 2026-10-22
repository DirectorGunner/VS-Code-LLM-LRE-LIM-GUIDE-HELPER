# kaizen.py scope research create

[Area index and available verbs](CLI_SCOPE_research.md).

Creates a research record in two calls: --initialize allocates its work folder, then the PLAN_INITIALIZE.json and TASKLIST.json written there create it with its ordered tasks, such as questions, source acquisition and assessment, and intake, and the published rules and definitions it follows. Use when part of a specification must be established before planning the work.

A research record is created in two calls. --initialize <words> allocates work/<yyyyMMddHHmm>_<words>/ under the project data root and answers the PLAN_INITIALIZE.json and TASKLIST.json paths to write there. Then --input_json <that folder>/PLAN_INITIALIZE.json creates the record, reading TASKLIST.json beside it in the same call, and stores the folder as the record's work_path. Any other request path is refused, and so is a folder that already holds a record. TASKLIST.json holds at least one task, and each task carries title, summary, action, and target, with destination for a move.

A research record follows the project's published rules and definitions, which are its design specification, so doctrine_ids must name at least one of them by display id, such as KAI-001. A request without doctrine_ids, or with an empty list, is refused with DENIED_REQUIRED_FIELDS and writes nothing. Only a published rule or definition can be named, so a draft that was never published is refused. The list may be revised later to be more thorough before the research is implemented. Each id is stored with the item's permanent id as both stood when the record was written, and `return` shows the stored ids. Add --permids to give permanent ids in place of display ids.

Usage: `kaizen.py scope research create [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `--permids` | flag | doctrine ids are permanent ids in place of display ids: the ids given on create and revise, and the ids shown on return |
| `--initialize` | flag | three or four lowercase words joined by underscores, at most 35 characters, naming the plan; allocates work/<yyyyMMddHHmm>_<words>/ under the project data root, records the allocation, and answers the PLAN_INITIALIZE.json and TASKLIST.json paths to write; refused together with --input_json |
| `title` | required field | one-line research name |
| `summary` | required field | what the research establishes |
| `doctrine_ids` | required field | the published rules and definitions the record's work follows, as an array of display ids such as KAI-001, or of permanent ids with --permids. Each must be published. At least one is required to create the record. On revise, the current list when omitted, and an empty list is refused |
| `body` | optional field | the research text: the part of the specification it defines, its questions, sources and intake, and any test or trial edits it carries |
| `plan_group_id` | optional field | the group this research record belongs to. A group holds one program, admitted when the group's second plan or research record is created, and the group's records are its members |
| `executor` | optional field | owner\|model\|either; unassigned when omitted. Accepted values: owner \| model \| either. |
| `skill_bindings` | optional field | skill address entries, at most 32 of at most 512 JSON bytes each: objects with skill, path relative to the skill store, content_sha256, the 64 lowercase hex sha256 of the file or of its line span, and reason, plus optional line_start and line_end given together, and optional discovery_source, where the binding was found |
| `design_spec_path` | optional field | path to a specification manifest; omission inherits the revision binding and null clears it |

Example: `kaizen.py scope research create --input_json request.json --output_json`
