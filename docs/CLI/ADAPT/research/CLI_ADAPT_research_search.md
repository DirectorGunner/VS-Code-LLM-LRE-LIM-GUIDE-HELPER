# kaizen.py adapt research search

[Area index and available verbs](CLI_ADAPT_research.md).

Finds research records by text, or lists every one in order. Use when looking for research on a subject, or the record a research task belongs to.

Usage: `kaizen.py adapt research search [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--query` | flag | search text; without it, search enumerates every eligible record in deterministic order |
| `--status` | flag | keep only the rows whose state is exactly this value. Accepted values: ready \| progressing \| implemented \| completed \| abandoned. |
| `--limit` | flag | most rows returned; each leaf's own default when omitted |

Example: `kaizen.py adapt research search --query "topic" --output_json`
