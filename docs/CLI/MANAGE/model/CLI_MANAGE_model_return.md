# kaizen.py manage model return

[Area index and available verbs](CLI_MANAGE_model.md).

Returns one registered model endpoint by id with its lanes, model, priority, health and last probe. Use when checking an endpoint's configuration or health.

Usage: `kaizen.py manage model return [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--id` | flag | ID of the record to read or change |

Example: `kaizen.py manage model return --id be_... --output_json`
