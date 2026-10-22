# kaizen.py manage report create

[Area index and available verbs](CLI_MANAGE_report.md).

Generates a report from recorded work, an inventory of tasks, the ledger, lessons, evidence, lab cases, sources or anti-patterns, a weekly, monthly or yearly period, or a topic, and saves its path and hash. Use when the owner asks for a summary of recorded work.

Usage: `kaizen.py manage report create [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `kind` | required field | task, ledger, learning, evidence, lab_case, source, anti_pattern, weekly, monthly, yearly or topic; topic requires query. Accepted values: task \| ledger \| learning \| evidence \| lab_case \| source \| anti_pattern \| weekly \| monthly \| yearly \| topic. |
| `query` | optional field | free text matched against the kind's records |
| `limit` | optional field | maximum rows in the report; 50 when omitted |
| `scope` | optional field | scope label recorded with the report; project when omitted |
| `severity` | optional field | severity filter, accepted on the evidence kind only |
| `actionability` | optional field | actionability filter, accepted on the evidence kind only |

Example: `kaizen.py manage report create --input_json request.json --output_json`
