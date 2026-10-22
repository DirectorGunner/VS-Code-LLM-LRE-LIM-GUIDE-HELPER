# kaizen.py verify audit search

[Area index and available verbs](CLI_VERIFY_audit.md).

Lists the audit checks and names the active and the last completed recorded lint runs, whose ids `verify audit return` reads. Use when looking for the newest whole-codebase lint run to read its findings.

Usage: `kaizen.py verify audit search [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--query` | flag | search text; without it, search enumerates every eligible record in deterministic order |
| `--limit` | flag | most rows returned; each leaf's own default when omitted |

Example: `kaizen.py verify audit search --query "topic" --output_json`
