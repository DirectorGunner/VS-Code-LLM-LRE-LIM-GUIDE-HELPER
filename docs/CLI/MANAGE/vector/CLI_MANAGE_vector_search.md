# kaizen.py manage vector search

[Area index and available verbs](CLI_MANAGE_vector.md).

Reports the code-vector store's build, profile and capacity state with its warnings, or the rows matching text; it does not search code. Use when checking vector coverage before relying on code-vector search.

Usage: `kaizen.py manage vector search [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--query` | flag | search text; without it, search enumerates every eligible record in deterministic order |
| `--limit` | flag | most rows returned; each leaf's own default when omitted |

Example: `kaizen.py manage vector search --query "topic" --output_json`
