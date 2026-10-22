# kaizen.py verify annotation search

[Area index and available verbs](CLI_VERIFY_annotation.md).

Finds annotations by text, or lists every one in order. Use before verifying work on a record or a file, to see what was noticed there earlier.

Usage: `kaizen.py verify annotation search [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--query` | flag | search text; without it, search enumerates every eligible record in deterministic order |
| `--limit` | flag | most rows returned; each leaf's own default when omitted |

Example: `kaizen.py verify annotation search --query "topic" --output_json`
