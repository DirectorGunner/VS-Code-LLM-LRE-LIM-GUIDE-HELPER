# kaizen.py improve lab_case return

[Area index and available verbs](CLI_IMPROVE_lab_case.md).

Returns one lab case by id with its category, scope, status, fixture path and expected behavior. Use when reading what a case expects before proposing or judging variants.

Usage: `kaizen.py improve lab_case return [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--id` | flag | ID of the record to read or change |

Example: `kaizen.py improve lab_case return --id qe_... --output_json`
