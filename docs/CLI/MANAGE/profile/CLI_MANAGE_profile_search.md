# kaizen.py manage profile search

[Area index and available verbs](CLI_MANAGE_profile.md).

Lists the owner mode profiles with their permission modes and write roots, or those matching text. Use when choosing or reviewing profiles.

Usage: `kaizen.py manage profile search [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--query` | flag | search text; without it, search enumerates every eligible record in deterministic order |
| `--limit` | flag | most rows returned; each leaf's own default when omitted |

Example: `kaizen.py manage profile search --query "topic" --output_json`
