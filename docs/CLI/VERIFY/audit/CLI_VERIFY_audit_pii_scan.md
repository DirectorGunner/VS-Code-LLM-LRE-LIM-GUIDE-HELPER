# kaizen.py verify audit pii_scan

[Area index and available verbs](CLI_VERIFY_audit.md).

Scans text, given inline or as a file, for secrets and personal data, records the scan, and answers with its hits. Use before text that may hold credentials, keys or personal details is stored in a record, a report or a delegation packet.

Usage: `kaizen.py verify audit pii_scan [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `--report` | flag | write the whole answer to a report file under work/ whatever its length, and return the counts and its path |
| `prompt` | optional field | the text to scan |
| `body` | optional field | the text to scan, read when prompt is absent |
| `path` | optional field | a file holding the text to scan, read when prompt and body are absent |
| `task_id` | optional field | the task the scan record names |
| `trace_id` | optional field | the trace the scan record names |
| `summary` | optional field | what the scan covered; a count of its hits when omitted |

Example: `kaizen.py verify audit pii_scan --input_json request.json --output_json`
