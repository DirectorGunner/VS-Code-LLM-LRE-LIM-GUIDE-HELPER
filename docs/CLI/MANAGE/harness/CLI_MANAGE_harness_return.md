# kaizen.py manage harness return

[Area index and available verbs](CLI_MANAGE_harness.md).

Returns one registered harness by id with its measured facts. Use when a harness's recorded version or capabilities are needed.

Usage: `kaizen.py manage harness return [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--id` | flag | ID of the record to read or change |

Example: `kaizen.py manage harness return --id codex --output_json`
