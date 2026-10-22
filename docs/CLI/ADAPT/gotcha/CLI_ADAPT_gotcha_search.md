# kaizen.py adapt gotcha search

[Area index and available verbs](CLI_ADAPT_gotcha.md).

Finds GOTCHA lessons by text or state, where the work happens; every GOTCHA write is a `manage gotcha` verb. Use before work in an area where a known model execution problem may repeat, to read the lessons that apply.

Usage: `kaizen.py adapt gotcha search [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--query` | flag | search text; without it, search enumerates every eligible record in deterministic order |
| `--status` | flag | keep only the rows whose state is exactly this value |
| `--limit` | flag | most rows returned; each leaf's own default when omitted |

Example: `kaizen.py adapt gotcha search --query "topic" --output_json`
