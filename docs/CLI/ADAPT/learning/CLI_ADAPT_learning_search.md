# kaizen.py adapt learning search

[Area index and available verbs](CLI_ADAPT_learning.md).

Finds LEARNING records by text or status. Use before recording a model performance problem, to find an existing record it repeats, or when reviewing the open lessons.

Usage: `kaizen.py adapt learning search [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--query` | flag | search text; without it, search enumerates every eligible record in deterministic order |
| `--status` | flag | keep only the rows whose state is exactly this value |
| `--limit` | flag | most rows returned; each leaf's own default when omitted |

Example: `kaizen.py adapt learning search --query "topic" --output_json`
