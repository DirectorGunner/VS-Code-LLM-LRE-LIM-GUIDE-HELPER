# kaizen.py scope goal search

[Area index and available verbs](CLI_SCOPE_goal.md).

Finds goals by text, or lists every goal in order. Use when locating an existing goal before creating one or linking work to it.

Usage: `kaizen.py scope goal search [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--query` | flag | search text; without it, search enumerates every eligible record in deterministic order |
| `--limit` | flag | most rows returned; each leaf's own default when omitted |

Example: `kaizen.py scope goal search --query "topic" --output_json`
