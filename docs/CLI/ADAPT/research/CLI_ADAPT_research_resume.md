# kaizen.py adapt research resume

[Area index and available verbs](CLI_ADAPT_research.md).

Reads a research record's current work: its state and its next ready tasks, such as questions to answer, sources to acquire and assess, and intake. Use when starting or returning to research execution.

Usage: `kaizen.py adapt research resume [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--id` | flag | ID of the record to read or change |

Example: `kaizen.py adapt research resume --id p_... --output_json`
