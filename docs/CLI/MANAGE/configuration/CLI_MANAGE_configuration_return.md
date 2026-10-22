# kaizen.py manage configuration return

[Area index and available verbs](CLI_MANAGE_configuration.md).

Returns one recorded configuration generation by id with every value it held, or, given a setting key, that key's value in every generation. Use when checking what a setting used to be.

Usage: `kaizen.py manage configuration return [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--id` | flag | ID of the record to read or change |

Example: `kaizen.py manage configuration return --id <cfs_... or a setting key> --output_json`
