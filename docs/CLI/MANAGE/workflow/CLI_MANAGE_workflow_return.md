# kaizen.py manage workflow return

[Area index and available verbs](CLI_MANAGE_workflow.md).

Returns one registered workflow by id with its path, hash and notes. Use when inspecting a workflow before running it.

Usage: `kaizen.py manage workflow return [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--id` | flag | ID of the record to read or change |

Example: `kaizen.py manage workflow return --id gen_... --output_json`
