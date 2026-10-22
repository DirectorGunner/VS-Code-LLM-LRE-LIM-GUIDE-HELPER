# kaizen.py manage database purge

[Area index and available verbs](CLI_MANAGE_database.md).

Plans the removal of named root records, or applies exactly that saved plan once its plan_sha256 is confirmed. Use when the owner asks for specific records to be deleted from the control database.

Usage: `kaizen.py manage database purge [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `action` | required field | plan\|apply. plan reads targets and returns a saved plan; apply takes that saved plan whole with confirm_plan equal to its plan_sha256. Accepted values: plan \| apply. |
| `targets` | optional field | plan: a list of objects with table and record_ids naming the ordinary root records to purge |
| `confirm_plan` | optional field | apply: the plan_sha256 of the saved plan being applied |

Example: `kaizen.py manage database purge --input_json request.json --output_json`
