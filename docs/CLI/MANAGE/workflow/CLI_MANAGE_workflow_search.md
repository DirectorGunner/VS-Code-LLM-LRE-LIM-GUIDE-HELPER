# kaizen.py manage workflow search

[Area index and available verbs](CLI_MANAGE_workflow.md).

Lists the registered workflows, or those matching text. Use when finding a workflow id to run or inspect.

Usage: `kaizen.py manage workflow search [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--query` | flag | search text; without it, search enumerates every eligible record in deterministic order |
| `--limit` | flag | most rows returned; each leaf's own default when omitted |

Example: `kaizen.py manage workflow search --query "topic" --output_json`
