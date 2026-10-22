# kaizen.py adapt goal search

[Area index and available verbs](CLI_ADAPT_goal.md).

Finds goals by text, or lists every goal in order. Use when locating the goal a piece of work belongs to.

Usage: `kaizen.py adapt goal search [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--query` | flag | search text; without it, search enumerates every eligible record in deterministic order |
| `--limit` | flag | most rows returned; each leaf's own default when omitted |

Example: `kaizen.py adapt goal search --query "topic" --output_json`
