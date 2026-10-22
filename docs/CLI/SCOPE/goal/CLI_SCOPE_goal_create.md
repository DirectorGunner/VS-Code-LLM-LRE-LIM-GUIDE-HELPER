# kaizen.py scope goal create

[Area index and available verbs](CLI_SCOPE_goal.md).

Creates a goal: a durable statement of user intent, with optional scope, assumptions and acceptance criteria, listing the plans, programs and research records its work consists of. Use when the user states an outcome that spans one or more plans and should outlive any session.

Usage: `kaizen.py scope goal create [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `title` | required field | one-line goal name |
| `summary` | required field | what the goal achieves |
| `goal_text` | required field | the statement of intent |
| `scope_text` | optional field | what the goal covers and excludes |
| `assumptions` | optional field | the assumptions the goal rests on |
| `acceptance_criteria` | optional field | the verifiable criteria that complete the goal |
| `work_ids` | optional field | the ids of the plans, programs and research records the goal's work consists of, as an array; each must exist. On revise, the current list when omitted |

Example: `kaizen.py scope goal create --input_json request.json --output_json`
