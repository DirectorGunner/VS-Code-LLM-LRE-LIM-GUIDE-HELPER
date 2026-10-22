# kaizen.py scope program revise

[Area index and available verbs](CLI_SCOPE_program.md).

Revises a program's text or its member manifest, guarded by its current revision id. Use when the program's description changes or a member must be pinned to a newer plan revision.

Usage: `kaizen.py scope program revise [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `--id` | flag | ID of the record to read or change |
| `expected_revision_id` | required field | the record's current revision id, read from this area's `return` verb. A stale value is refused rather than overwritten |
| `title` | optional field | one-line program name |
| `summary` | optional field | what the program achieves |
| `body` | optional field | the program text |
| `members` | optional field | the records the program runs, as an ordered array of objects with plan_id and plan_revision_id, an exact revision of a plan or research record in the program's group; on revise, the current manifest when omitted. Each member's execution_order is its list position, assigned on every write and refused as an input; a plan or research record created into the group joins as the last member, and `scope program reorder` moves them |

Example: `kaizen.py scope program revise --id prg_... --input_json request.json --output_json`
