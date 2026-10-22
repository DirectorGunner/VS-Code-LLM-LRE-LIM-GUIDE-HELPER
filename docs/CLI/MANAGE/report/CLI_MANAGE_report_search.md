# kaizen.py manage report search

[Area index and available verbs](CLI_MANAGE_report.md).

Finds saved reports by kind or text, newest first, with each report's id, path, summary and hash, without generating one. Use before creating a report, to find an existing one.

Usage: `kaizen.py manage report search [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--kind` | flag | task, ledger, learning, evidence, lab_case, source, anti_pattern, weekly, monthly, yearly or topic; omit for all kinds. Accepted values: task \| ledger \| learning \| evidence \| lab_case \| source \| anti_pattern \| weekly \| monthly \| yearly \| topic. |
| `--query` | flag | case-insensitive text in saved report metadata; omit to list reports, newest first |
| `--limit` | flag | maximum matching reports; without a query or limit, return all saved reports |

Example: `kaizen.py manage report search --query "topic" --output_json`
