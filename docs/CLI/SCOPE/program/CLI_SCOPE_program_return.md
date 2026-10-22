# kaizen.py scope program return

[Area index and available verbs](CLI_SCOPE_program.md).

Returns one program by id with its text, members in run order with their pinned revisions, and current revision id. Use when reading the program's manifest or its revision id before revising it.

Usage: `kaizen.py scope program return [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--id` | flag | ID of the record to read or change |

Example: `kaizen.py scope program return --id prg_... --output_json`
