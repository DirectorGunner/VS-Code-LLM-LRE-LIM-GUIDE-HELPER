# kaizen.py improve lab_case search

[Area index and available verbs](CLI_IMPROVE_lab_case.md).

Finds lab cases by text or exact status, or lists every one in order. Use before creating a case, to find an existing one, or when choosing the cases a contract's variants must meet.

Usage: `kaizen.py improve lab_case search [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--query` | flag | search text; without it, search enumerates every eligible record in deterministic order |
| `--status` | flag | keep only the rows whose state is exactly this value |
| `--limit` | flag | most rows returned; each leaf's own default when omitted |

Example: `kaizen.py improve lab_case search --query "topic" --output_json`
