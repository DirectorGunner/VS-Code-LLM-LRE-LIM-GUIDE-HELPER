# kaizen.py improve lab return

[Area index and available verbs](CLI_IMPROVE_lab.md).

Returns one lab proposal by id with its variant text, the owner's verdict and priority, and the judge's suggested pair. Use when reviewing a proposal before recording a decision on it.

Usage: `kaizen.py improve lab return [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--id` | flag | ID of the record to read or change |

Example: `kaizen.py improve lab return --id ip_... --output_json`
