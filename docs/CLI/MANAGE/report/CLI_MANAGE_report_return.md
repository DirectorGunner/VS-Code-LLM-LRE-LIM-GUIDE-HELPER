# kaizen.py manage report return

[Area index and available verbs](CLI_MANAGE_report.md).

Returns one saved report's id, kind, scope, path, summary and hash; its content is in the file at that path. Use when a report is cited by id.

Usage: `kaizen.py manage report return [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--id` | flag | ID of the record to read or change |

Example: `kaizen.py manage report return --id <generated-report-id> --output_json`
