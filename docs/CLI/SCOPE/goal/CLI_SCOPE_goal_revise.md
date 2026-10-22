# kaizen.py scope goal revise

[Area index and available verbs](CLI_SCOPE_goal.md).

Revises a goal's text, scope, assumptions, acceptance criteria or listed work, guarded by its current revision id. Use when the user's intent changes or new plans, programs or research records join the goal.

Usage: `kaizen.py scope goal revise [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `--id` | flag | ID of the record to read or change |
| `expected_revision_id` | required field | the record's current revision id, read from this area's `return` verb. A stale value is refused rather than overwritten |
| `title` | optional field | one-line goal name |
| `summary` | optional field | what the goal achieves |
| `goal_text` | optional field | the statement of intent |
| `scope_text` | optional field | what the goal covers and excludes |
| `assumptions` | optional field | the assumptions the goal rests on |
| `acceptance_criteria` | optional field | the verifiable criteria that complete the goal |
| `work_ids` | optional field | the ids of the plans, programs and research records the goal's work consists of, as an array; each must exist. On revise, the current list when omitted |

Example: `kaizen.py scope goal revise --id g_... --input_json request.json --output_json`
