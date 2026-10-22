# kaizen.py verify learned return

[Area index and available verbs](CLI_VERIFY_learned.md).

Returns one LEARNED lesson by id with its root cause, rejected alternative, evidence and status. Use when a search row, a trace or a report names a lesson and its detail is needed.

Usage: `kaizen.py verify learned return [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--id` | flag | ID of the record to read or change |

Example: `kaizen.py verify learned return --id ld_... --output_json`
