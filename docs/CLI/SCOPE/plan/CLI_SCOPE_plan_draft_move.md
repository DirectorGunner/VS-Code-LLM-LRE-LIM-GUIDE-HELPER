# kaizen.py scope plan draft_move

[Area index and available verbs](CLI_SCOPE_plan.md).

Sets the anchor one draft line goes after: another line's key, a task of the plan, or first. Use to change where a drafted task runs.

Usage: `kaizen.py scope plan draft_move [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--id` | flag | ID of the record to read or change |
| `--set` | flag | repeatable key=value pair, declared only by effect leaves whose payload is scalar-only and all-string; mutually exclusive with --input_json |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `key` | required field | the line's key, d followed by a number; the tool assigns the next one when it is left out |
| `after` | required field | where the line goes: the key of another line, a task id of the plan, or first |

Example: `kaizen.py scope plan draft_move --id <wa_... or p_...> --input_json request.json --output_json`
