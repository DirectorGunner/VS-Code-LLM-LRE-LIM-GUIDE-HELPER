# kaizen.py adapt program abandon

[Area index and available verbs](CLI_ADAPT_program.md).

Abandons a program, every ready or progressing member and each such member's ready tasks in one transaction, with one reason. A revision of the program afterwards returns it to progressing or ready, returning what its abandonment abandoned. Use when the owner drops the program or it can no longer proceed.

Usage: `kaizen.py adapt program abandon [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `--id` | flag | ID of the record to read or change |
| `--set` | flag | repeatable key=value pair, declared only by effect leaves whose payload is scalar-only and all-string; mutually exclusive with --input_json |
| `expected_revision_id` | required field | the record's current revision id, read from this area's `return` verb. A stale value is refused rather than overwritten |
| `reason` | required field | why the record is abandoned; recorded with the transition |

Example: `kaizen.py adapt program abandon --id prg_... --input_json request.json --output_json`
