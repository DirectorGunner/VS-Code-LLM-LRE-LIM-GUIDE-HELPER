# kaizen.py verify learned trace

[Area index and available verbs](CLI_VERIFY_learned.md).

Returns one LEARNED lesson with the LEARNING it was promoted from and the GOTCHA promoted from it when one exists, in one read. Use when checking where a lesson came from or whether the owner promoted it.

Usage: `kaizen.py verify learned trace [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--id` | flag | ID of the record to read or change |

Example: `kaizen.py verify learned trace --id ld_... --output_json`
