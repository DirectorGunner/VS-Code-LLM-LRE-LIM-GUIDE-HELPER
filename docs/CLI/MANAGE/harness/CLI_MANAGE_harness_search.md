# kaizen.py manage harness search

[Area index and available verbs](CLI_MANAGE_harness.md).

Finds registered harnesses by text, or lists them in order. Use when looking up which harnesses are registered.

Usage: `kaizen.py manage harness search [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--query` | flag | search text; without it, search enumerates every eligible record in deterministic order |
| `--limit` | flag | most rows returned; each leaf's own default when omitted |

Example: `kaizen.py manage harness search --query "topic" --output_json`
