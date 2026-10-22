# kaizen.py adapt annotation add

[Area index and available verbs](CLI_ADAPT_annotation.md).

Records an annotation: one observation, made during execution, about a record such as a goal, plan, task or blocker, or about a code file or line range, that lies outside the work in hand, kept for later review. Use when something worth remembering turns up in passing and acting on it now would leave the current task's scope.

Usage: `kaizen.py adapt annotation add [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `target_type` | required field | code, goal, goal_revision, plan, plan_revision, task, task_revision, plan_qa, blocker, gotcha, learning, learned, retrospective, research, or session_turn; research stays unavailable. Accepted values: code \| goal \| goal_revision \| plan \| plan_revision \| task \| task_revision \| plan_qa \| blocker \| gotcha \| learning \| learned \| retrospective \| research \| session_turn. |
| `target_id` | required field | the record id; for a code target, a path relative to the project folder |
| `body` | required field | the note, one observation within the summary character bound |
| `owning_layer` | optional field | the writing family's own layer, which is what an omitted value records; any other value is refused |
| `line_start` | optional field | first line of a code target, inside the file |
| `line_end` | optional field | last line of a code target, at or after line_start and inside the file |
| `replaces_annotation_id` | optional field | a prior note this one replaces |

Example: `kaizen.py adapt annotation add --input_json request.json --output_json`
