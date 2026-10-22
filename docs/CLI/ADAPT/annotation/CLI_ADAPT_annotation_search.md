# kaizen.py adapt annotation search

[Area index and available verbs](CLI_ADAPT_annotation.md).

Finds annotations by text, or returns the notes nearest a goal, plan or task id up the work hierarchy, or nearest a code position given as path or path:line. Use before starting or resuming work at a record or a file, to see what was noticed there earlier.

Usage: `kaizen.py adapt annotation search [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--query` | flag | search text; without it, search enumerates every eligible record in deterministic order |
| `--limit` | flag | most rows returned; each leaf's own default when omitted |
| `--id` | flag | a goal, plan, or task id; the notes nearest that position up the work hierarchy are returned |
| `--match` | flag | a code position as path or path:line; the notes nearest that position are returned |

Example: `kaizen.py adapt annotation search --query "topic" --output_json`
