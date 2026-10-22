# kaizen.py manage skills search

[Area index and available verbs](CLI_MANAGE_skills.md).

Reports each store skill's validation and link state across the hosts, or the named skills only. Use when checking which skills are valid and linked.

Usage: `kaizen.py manage skills search [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--query` | flag | search text; without it, search enumerates every eligible record in deterministic order |
| `--limit` | flag | most rows returned; each leaf's own default when omitted |

Example: `kaizen.py manage skills search --query "topic" --output_json`
