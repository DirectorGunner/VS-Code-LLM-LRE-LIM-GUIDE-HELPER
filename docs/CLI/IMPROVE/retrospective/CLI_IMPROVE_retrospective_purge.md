# kaizen.py improve retrospective purge

[Area index and available verbs](CLI_IMPROVE_retrospective.md).

Deletes the named retrospectives without a backup; a version whose replacement is not named too is refused, so a chain is purged whole from the named version forward. Use only when the owner asks for those retrospectives to be removed.

Usage: `kaizen.py improve retrospective purge [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `retrospective_ids` | required field | the retrospectives to delete, as a nonempty list of ids; a named retrospective's replacement is named too |

Example: `kaizen.py improve retrospective purge --input_json request.json --output_json`
