# kaizen.py manage configuration search

[Area index and available verbs](CLI_MANAGE_configuration.md).

Lists the recorded configuration generations, newest first. Use when choosing a generation to read or compare.

Usage: `kaizen.py manage configuration search [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--query` | flag | search text; without it, search enumerates every eligible record in deterministic order |
| `--limit` | flag | most rows returned; each leaf's own default when omitted |

Example: `kaizen.py manage configuration search --query "topic" --output_json`
