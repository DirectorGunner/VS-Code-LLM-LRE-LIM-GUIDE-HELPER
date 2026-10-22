# kaizen.py adapt situation search

[Area index and available verbs](CLI_ADAPT_situation.md).

Lists the records the situation report accepts, most recently touched first. Use when the id of the record to report on is no longer known.

Usage: `kaizen.py adapt situation search [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--query` | flag | search text; without it, search enumerates every eligible record in deterministic order |
| `--status` | flag | keep only the rows whose state is exactly this value. Accepted values: ready \| progressing \| implemented \| completed \| abandoned. |
| `--limit` | flag | most rows returned; each leaf's own default when omitted |

Example: `kaizen.py adapt situation search --query "topic" --output_json`
