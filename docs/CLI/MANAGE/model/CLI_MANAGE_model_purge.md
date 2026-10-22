# kaizen.py manage model purge

[Area index and available verbs](CLI_MANAGE_model.md).

Deletes one registered remote model endpoint by id. Use when an endpoint is retired.

Usage: `kaizen.py manage model purge [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--id` | flag | ID of the record to read or change |

Example: `kaizen.py manage model purge --id be_... --output_json`
