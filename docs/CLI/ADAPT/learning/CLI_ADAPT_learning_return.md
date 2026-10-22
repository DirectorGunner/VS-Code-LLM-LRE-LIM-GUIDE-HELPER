# kaizen.py adapt learning return

[Area index and available verbs](CLI_ADAPT_learning.md).

Returns one LEARNING by id with its evidence, category, priority and status. Use when a search row or a report names a LEARNING and its detail is needed.

Usage: `kaizen.py adapt learning return [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--id` | flag | ID of the record to read or change |

Example: `kaizen.py adapt learning return --id l_... --output_json`
