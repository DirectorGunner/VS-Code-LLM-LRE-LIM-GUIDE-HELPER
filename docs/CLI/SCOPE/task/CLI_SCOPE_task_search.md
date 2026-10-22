# kaizen.py scope task search

[Area index and available verbs](CLI_SCOPE_task.md).

Finds tasks by text, or lists the tasks of one plan or research record with --plan. Use when locating a task before revising, deleting or reordering it.

Usage: `kaizen.py scope task search [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--query` | flag | search text; without it, search enumerates every eligible record in deterministic order |
| `--plan` | flag | exact id of the owning plan or research record; bounds the search to what it owns |
| `--limit` | flag | most rows returned; each leaf's own default when omitted |

Example: `kaizen.py scope task search --query "topic" --output_json`
