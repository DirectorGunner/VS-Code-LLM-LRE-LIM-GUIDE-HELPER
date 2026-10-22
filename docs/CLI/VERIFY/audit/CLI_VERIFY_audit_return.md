# kaizen.py verify audit return

[Area index and available verbs](CLI_VERIFY_audit.md).

Returns the findings of one recorded lint run by its run id. Use when `verify audit search` or a report names a lint run and its findings are needed.

Usage: `kaizen.py verify audit return [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--id` | flag | ID of the record to read or change |

Example: `kaizen.py verify audit return --id <audit-run-id> --output_json`
