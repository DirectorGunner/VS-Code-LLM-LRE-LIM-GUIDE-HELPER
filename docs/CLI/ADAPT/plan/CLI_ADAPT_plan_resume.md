# kaizen.py adapt plan resume

[Area index and available verbs](CLI_ADAPT_plan.md).

Reads a plan's current work: its state and its next ready tasks. Use when starting or returning to a plan's execution, to know what to do next.

Usage: `kaizen.py adapt plan resume [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--id` | flag | ID of the record to read or change |

Example: `kaizen.py adapt plan resume --id p_... --output_json`
