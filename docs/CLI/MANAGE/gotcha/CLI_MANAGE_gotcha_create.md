# kaizen.py manage gotcha create

[Area index and available verbs](CLI_MANAGE_gotcha.md).

Promotes a LEARNED lesson to a GOTCHA with a title, summary, body and optional fix plan, only after the owner confirms permission at a prompt. Use when the owner decides a validated lesson must guard future work.

Usage: `kaizen.py manage gotcha create [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `learned_id` | required field | the LEARNED the GOTCHA is promoted from |
| `title` | required field | one-line GOTCHA name |
| `summary` | required field | the pitfall in one paragraph |
| `body` | required field | detail beyond the summary |
| `fix_plan_id` | optional field | the plan that carries the fix, when one exists |

Example: `kaizen.py manage gotcha create --input_json request.json --output_json`
