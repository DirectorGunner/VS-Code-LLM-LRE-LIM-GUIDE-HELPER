# kaizen.py adapt program resume

[Area index and available verbs](CLI_ADAPT_program.md).

Derives a program's next ready member and that member's next ready task from record states, and returns the newest checkpoint note. Use when starting or returning to a program's execution.

Usage: `kaizen.py adapt program resume [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--id` | flag | ID of the record to read or change |

Example: `kaizen.py adapt program resume --id prg_... --output_json`
