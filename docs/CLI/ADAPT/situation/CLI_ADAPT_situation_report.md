# kaizen.py adapt situation report

[Area index and available verbs](CLI_ADAPT_situation.md).

Reports the current ADAPT state around one goal, program, plan or research record, computed in one read and stored nowhere: its state, its items by state, the last completed and next open item, the state move it can take, the path above it, and the open blockers and active lessons on the tasks under it. Use when resuming work or checking progress on a record.

Usage: `kaizen.py adapt situation report [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--id` | flag | ID of the record to read or change |

Example: `kaizen.py adapt situation report --id <g_..., prg_... or p_...> --output_json`
