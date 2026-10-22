# kaizen.py adapt goal return

[Area index and available verbs](CLI_ADAPT_goal.md).

Returns one goal by id with its state, listed records and current revision id. Use when the full goal is needed, or its revision id before implementing, completing or abandoning it.

Usage: `kaizen.py adapt goal return [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--id` | flag | ID of the record to read or change |

Example: `kaizen.py adapt goal return --id g_... --output_json`
