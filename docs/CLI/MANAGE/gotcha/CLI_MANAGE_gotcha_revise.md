# kaizen.py manage gotcha revise

[Area index and available verbs](CLI_MANAGE_gotcha.md).

Changes a GOTCHA's status, summary, body or fix plan, only after the owner confirms permission at a prompt. Use when the owner resolves, supersedes or rewords a GOTCHA.

Usage: `kaizen.py manage gotcha revise [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `--id` | flag | ID of the record to read or change |
| `status` | optional field | active\|resolved\|superseded. Accepted values: active \| resolved \| superseded. |
| `summary` | optional field | the replacement summary |
| `body` | optional field | the replacement body |
| `fix_plan_id` | optional field | the plan that carries the fix |

Example: `kaizen.py manage gotcha revise --id got_... --input_json request.json --output_json`
