# kaizen.py scope program search

[Area index and available verbs](CLI_SCOPE_program.md).

Finds programs by text, or lists every program in order. Use when locating an existing program before creating one.

Usage: `kaizen.py scope program search [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--query` | flag | search text; without it, search enumerates every eligible record in deterministic order |
| `--status` | flag | keep only the rows whose state is exactly this value. Accepted values: ready \| progressing \| implemented \| completed \| abandoned. |
| `--limit` | flag | most rows returned; each leaf's own default when omitted |

Example: `kaizen.py scope program search --query "topic" --output_json`
