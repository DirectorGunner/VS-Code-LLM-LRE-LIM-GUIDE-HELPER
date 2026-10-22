# kaizen.py scope answer return

[Area index and available verbs](CLI_SCOPE_answer.md).

Returns one answer by its question's id with its text, attribution, pinned record revision and evidence. Use when a decision recorded during specification must be read exactly, such as before building on it.

Usage: `kaizen.py scope answer return [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--id` | flag | ID of the record to read or change |

Example: `kaizen.py scope answer return --id pqa_... --output_json`
