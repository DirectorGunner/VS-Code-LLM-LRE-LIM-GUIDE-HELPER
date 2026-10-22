# kaizen.py verify learned search

[Area index and available verbs](CLI_VERIFY_learned.md).

Finds LEARNED lessons by text or exact state, or lists every one in order. Use before promoting a LEARNING, to find a lesson it repeats, or when reviewing lessons waiting for the owner.

Usage: `kaizen.py verify learned search [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--query` | flag | search text; without it, search enumerates every eligible record in deterministic order |
| `--status` | flag | keep only the rows whose state is exactly this value |
| `--limit` | flag | most rows returned; each leaf's own default when omitted |

Example: `kaizen.py verify learned search --query "topic" --output_json`
