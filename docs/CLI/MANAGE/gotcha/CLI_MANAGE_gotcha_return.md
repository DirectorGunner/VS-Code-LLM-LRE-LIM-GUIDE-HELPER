# kaizen.py manage gotcha return

[Area index and available verbs](CLI_MANAGE_gotcha.md).

Returns one GOTCHA by id with its lesson and status. Use when a search row or a report names a GOTCHA and its full text is needed.

Usage: `kaizen.py manage gotcha return [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--id` | flag | ID of the record to read or change |

Example: `kaizen.py manage gotcha return --id got_... --output_json`
