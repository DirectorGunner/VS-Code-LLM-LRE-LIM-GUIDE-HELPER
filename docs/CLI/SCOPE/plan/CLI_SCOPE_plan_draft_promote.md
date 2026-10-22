# kaizen.py scope plan draft_promote

[Area index and available verbs](CLI_SCOPE_plan.md).

Checks the draft again and refuses on any problem, then creates the plan from PLAN_INITIALIZE.json and the lines with the owner's approval recorded, or creates each line's task in its plan at its place. Use once the owner has approved the draft.

Usage: `kaizen.py scope plan draft_promote [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--id` | flag | ID of the record to read or change |
| `--set` | flag | repeatable key=value pair, declared only by effect leaves whose payload is scalar-only and all-string; mutually exclusive with --input_json |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `approval` | optional field | the owner's words approving the drafted tasks, recorded as the answer to an approval question on the plan; required for a new plan |

Example: `kaizen.py scope plan draft_promote --id <wa_... or p_...> --input_json request.json --output_json`
