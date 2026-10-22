# kaizen.py verify annotation revise

[Area index and available verbs](CLI_VERIFY_annotation.md).

Records a corrected note that replaces an earlier annotation on the same record or file, which stays archived. Use when a recorded verification observation turns out wrong or incomplete; an observation about a different record or file is a new annotation.

Usage: `kaizen.py verify annotation revise [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `--id` | flag | ID of the record to read or change |
| `target_type` | required field | code, goal, goal_revision, plan, plan_revision, task, task_revision, plan_qa, blocker, gotcha, learning, learned, retrospective, research, or session_turn; research stays unavailable. Accepted values: code \| goal \| goal_revision \| plan \| plan_revision \| task \| task_revision \| plan_qa \| blocker \| gotcha \| learning \| learned \| retrospective \| research \| session_turn. |
| `target_id` | required field | the record id; for a code target, a path relative to the project folder |
| `body` | required field | the note, one observation within the summary character bound |
| `owning_layer` | optional field | the writing family's own layer, which is what an omitted value records; any other value is refused |
| `line_start` | optional field | first line of a code target, inside the file |
| `line_end` | optional field | last line of a code target, at or after line_start and inside the file |

Example: `kaizen.py verify annotation revise --id ann_... --input_json request.json --output_json`
