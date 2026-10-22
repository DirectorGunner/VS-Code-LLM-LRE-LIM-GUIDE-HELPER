# kaizen.py scope source search

[Area index and available verbs](CLI_SCOPE_source.md).

Finds source assessments by text, or lists every one in order. Use before assessing a source, to see whether it or an earlier version is already recorded.

Usage: `kaizen.py scope source search [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--query` | flag | search text; without it, search enumerates every eligible record in deterministic order |
| `--limit` | flag | most rows returned; each leaf's own default when omitted |

Example: `kaizen.py scope source search --query "topic" --output_json`
