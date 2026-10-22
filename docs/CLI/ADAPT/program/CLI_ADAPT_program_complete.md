# kaizen.py adapt program complete

[Area index and available verbs](CLI_ADAPT_program.md).

Moves an implemented program to completed, on the owner's recorded approval when the program switch requires it. Use when every member is finished and the program's outcome is accepted.

Usage: `kaizen.py adapt program complete [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `--id` | flag | ID of the record to read or change |
| `--set` | flag | repeatable key=value pair, declared only by effect leaves whose payload is scalar-only and all-string; mutually exclusive with --input_json |
| `expected_revision_id` | required field | the record's current revision id, read from this area's `return` verb. A stale value is refused rather than overwritten |

Example: `kaizen.py adapt program complete --id prg_... --input_json request.json --output_json`
