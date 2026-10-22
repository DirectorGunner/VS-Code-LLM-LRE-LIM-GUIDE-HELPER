# kaizen.py improve retrospective search

[Area index and available verbs](CLI_IMPROVE_retrospective.md).

Finds retrospectives by text, or lists them in order. Use before opening a retrospective on a record, to continue an existing one instead of starting another.

Usage: `kaizen.py improve retrospective search [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--query` | flag | search text; without it, search enumerates every eligible record in deterministic order |
| `--limit` | flag | most rows returned; each leaf's own default when omitted |

Example: `kaizen.py improve retrospective search --query "topic" --output_json`
