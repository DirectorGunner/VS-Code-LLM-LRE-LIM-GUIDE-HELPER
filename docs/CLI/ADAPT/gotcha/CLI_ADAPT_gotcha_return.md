# kaizen.py adapt gotcha return

[Area index and available verbs](CLI_ADAPT_gotcha.md).

Returns one GOTCHA by id: a LEARNED lesson the user promoted, which may shape environment and codebase changes that address a verified model execution problem. Use when a search row or a report names a GOTCHA and its full lesson is needed before the work it guards.

Usage: `kaizen.py adapt gotcha return [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--id` | flag | ID of the record to read or change |

Example: `kaizen.py adapt gotcha return --id got_... --output_json`
