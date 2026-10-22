# kaizen.py manage bootstrap return

[Area index and available verbs](CLI_MANAGE_bootstrap.md).

Returns one recorded bootstrap generation by id with its template sections and the outputs each renders into. Use when inspecting what a bootstrap sync recorded.

Usage: `kaizen.py manage bootstrap return [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--id` | flag | ID of the record to read or change |

Example: `kaizen.py manage bootstrap return --id ID --output_json`
