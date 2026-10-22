# kaizen.py adapt task search

[Area index and available verbs](CLI_ADAPT_task.md).

Finds tasks by text, or lists the tasks of one plan or research record with --plan, in their order; --status keeps one state's tasks, such as the next ready ones, filtered before --limit counts them. Use when locating a task, finding the next ready tasks, or reviewing a plan's task list.

Usage: `kaizen.py adapt task search [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--query` | flag | search text; without it, search enumerates every eligible record in deterministic order |
| `--plan` | flag | exact id of the owning plan or research record; bounds the search to what it owns |
| `--status` | flag | keep only the rows whose state is exactly this value. Accepted values: ready \| completed \| abandoned. |
| `--limit` | flag | most rows returned; each leaf's own default when omitted |

Example: `kaizen.py adapt task search --query "topic" --output_json`
