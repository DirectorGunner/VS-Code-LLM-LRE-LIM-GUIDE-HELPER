# kaizen.py scope plan search

[Area index and available verbs](CLI_SCOPE_plan.md).

Finds plans by text, or lists every plan in order. Use when locating an existing plan before creating one or adding work to it.

Usage: `kaizen.py scope plan search [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--query` | flag | search text; without it, search enumerates every eligible record in deterministic order |
| `--status` | flag | keep only the rows whose state is exactly this value. Accepted values: ready \| progressing \| implemented \| completed \| abandoned. |
| `--limit` | flag | most rows returned; each leaf's own default when omitted |

Example: `kaizen.py scope plan search --query "topic" --output_json`
