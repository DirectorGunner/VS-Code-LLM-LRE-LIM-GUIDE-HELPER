# kaizen.py adapt program search

[Area index and available verbs](CLI_ADAPT_program.md).

Finds programs by text, or lists every program in order. Use when locating the program a piece of work belongs to.

Usage: `kaizen.py adapt program search [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--query` | flag | search text; without it, search enumerates every eligible record in deterministic order |
| `--status` | flag | keep only the rows whose state is exactly this value. Accepted values: ready \| progressing \| implemented \| completed \| abandoned. |
| `--limit` | flag | most rows returned; each leaf's own default when omitted |

Example: `kaizen.py adapt program search --query "topic" --output_json`
