# kaizen.py manage bootstrap search

[Area index and available verbs](CLI_MANAGE_bootstrap.md).

Finds recorded bootstrap generations by text, or lists them in order. Use when looking for the generation a render used or an earlier version of docs/BOOTSTRAP.md.

Usage: `kaizen.py manage bootstrap search [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--query` | flag | search text; without it, search enumerates every eligible record in deterministic order |
| `--limit` | flag | most rows returned; each leaf's own default when omitted |

Example: `kaizen.py manage bootstrap search --query "topic" --output_json`
