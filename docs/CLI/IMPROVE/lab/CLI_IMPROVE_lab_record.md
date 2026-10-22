# kaizen.py improve lab record

[Area index and available verbs](CLI_IMPROVE_lab.md).

Sets the owner's verdict, yes or no, and priority together on one lab proposal, kept apart from the judge's suggestion. Use when the owner decides a proposal after reading the lab's advisory judgment.

Usage: `kaizen.py improve lab record [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `id` | required field | the proposal this verdict decides, from `improve lab search` |
| `verdict` | required field | yes or no for the lab proposal decision. Accepted values: yes \| no. |
| `priority` | required field | low, normal, high, or critical: how urgent acting on the verdict is. Accepted values: low \| normal \| high \| critical. |

Example: `kaizen.py improve lab record --input_json request.json --output_json`
