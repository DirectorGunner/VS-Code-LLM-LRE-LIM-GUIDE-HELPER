# kaizen.py manage profile return

[Area index and available verbs](CLI_MANAGE_profile.md).

Returns one owner mode profile by name with its permission mode, write roots and summary. Use when checking what a profile allows.

Usage: `kaizen.py manage profile return [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--id` | flag | ID of the record to read or change |

Example: `kaizen.py manage profile return --id ID --output_json`
