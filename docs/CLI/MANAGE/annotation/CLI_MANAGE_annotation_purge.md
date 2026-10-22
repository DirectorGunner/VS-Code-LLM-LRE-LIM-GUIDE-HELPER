# kaizen.py manage annotation purge

[Area index and available verbs](CLI_MANAGE_annotation.md).

Deletes the named annotations, given as a list of ids; it is the only way a note is ever deleted. Use only when the owner asks for those notes to be removed.

Usage: `kaizen.py manage annotation purge [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `annotation_ids` | required field | the notes to delete, as a nonempty list of ids |

Example: `kaizen.py manage annotation purge --input_json request.json --output_json`
