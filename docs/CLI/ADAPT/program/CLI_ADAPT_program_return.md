# kaizen.py adapt program return

[Area index and available verbs](CLI_ADAPT_program.md).

Returns one program by id with its state, members and current revision id. Use when the full program record or its revision id is needed.

Usage: `kaizen.py adapt program return [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--id` | flag | ID of the record to read or change |

Example: `kaizen.py adapt program return --id prg_... --output_json`
