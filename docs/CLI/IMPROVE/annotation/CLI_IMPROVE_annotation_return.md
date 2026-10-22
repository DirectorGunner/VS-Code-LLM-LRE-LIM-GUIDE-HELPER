# kaizen.py improve annotation return

[Area index and available verbs](CLI_IMPROVE_annotation.md).

Returns one annotation by id with its target, note, owning layer and code lines. Use when a search row, a report or another record names an annotation and its full note is needed.

Usage: `kaizen.py improve annotation return [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--id` | flag | ID of the record to read or change |

Example: `kaizen.py improve annotation return --id ann_... --output_json`
