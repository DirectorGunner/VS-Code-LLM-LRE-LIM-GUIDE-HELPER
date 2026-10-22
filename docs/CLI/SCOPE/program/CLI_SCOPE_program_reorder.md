# kaizen.py scope program reorder

[Area index and available verbs](CLI_SCOPE_program.md).

Sets a new run order for every member of a program, given each member plan id once, each keeping its pinned revision. Use when the program's plans must run in a different order.

Usage: `kaizen.py scope program reorder [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `--id` | flag | ID of the record to read or change |
| `expected_revision_id` | required field | the record's current revision id, read from this area's `return` verb. A stale value is refused rather than overwritten |
| `plan_ids` | required field | every member plan id of the program, each once, in the order the plans are to run; each keeps its pinned revision and takes its list position as execution_order. `scope program return` lists them in their current order |

Example: `kaizen.py scope program reorder --id prg_... --input_json request.json --output_json`
