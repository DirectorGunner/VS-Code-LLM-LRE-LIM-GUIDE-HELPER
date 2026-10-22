# kaizen.py improve retrospective return

[Area index and available verbs](CLI_IMPROVE_retrospective.md).

Returns one retrospective by id with its anchor, notes, hypotheses and proposed changes. Use when continuing or reviewing a retrospective.

Usage: `kaizen.py improve retrospective return [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--id` | flag | ID of the record to read or change |

Example: `kaizen.py improve retrospective return --id ret_... --output_json`
