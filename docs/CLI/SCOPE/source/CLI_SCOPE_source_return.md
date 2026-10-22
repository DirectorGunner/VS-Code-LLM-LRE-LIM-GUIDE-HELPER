# kaizen.py scope source return

[Area index and available verbs](CLI_SCOPE_source.md).

Returns one source assessment by id with its location, version, license, hash and notes. Use when the work cites a source and its recorded assessment is needed.

Usage: `kaizen.py scope source return [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--id` | flag | ID of the record to read or change |

Example: `kaizen.py scope source return --id s_... --output_json`
