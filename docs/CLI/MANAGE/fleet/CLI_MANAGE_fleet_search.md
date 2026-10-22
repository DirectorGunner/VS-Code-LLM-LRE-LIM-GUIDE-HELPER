# kaizen.py manage fleet search

[Area index and available verbs](CLI_MANAGE_fleet.md).

Lists the fleet's node roster, or the nodes matching text. Use when finding a node id or checking which machines are registered.

Usage: `kaizen.py manage fleet search [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--query` | flag | search text; without it, search enumerates every eligible record in deterministic order |
| `--limit` | flag | most rows returned; each leaf's own default when omitted |

Example: `kaizen.py manage fleet search --query "topic" --output_json`
