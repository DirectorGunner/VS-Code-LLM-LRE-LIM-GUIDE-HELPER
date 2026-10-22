# kaizen.py adapt plan search

[Area index and available verbs](CLI_ADAPT_plan.md).

Finds plans by text, or lists every plan in order. Use when locating the plan a piece of work belongs to.

Usage: `kaizen.py adapt plan search [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--query` | flag | search text; without it, search enumerates every eligible record in deterministic order |
| `--status` | flag | keep only the rows whose state is exactly this value. Accepted values: ready \| progressing \| implemented \| completed \| abandoned. |
| `--limit` | flag | most rows returned; each leaf's own default when omitted |

Example: `kaizen.py adapt plan search --query "topic" --output_json`
