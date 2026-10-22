# kaizen.py scope program create

[Area index and available verbs](CLI_SCOPE_program.md).

Creates a program: the ordered execution manifest of a plan group's plan and research records, each pinned at an exact revision. Use when several plans or research records must run in a set order as one body of work.

Usage: `kaizen.py scope program create [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `plan_group_id` | required field | the plan group whose plan and research records this program orders. A group holds one program, and one is admitted automatically when the group's second plan or research record is created |
| `title` | required field | one-line program name |
| `summary` | required field | what the program achieves |
| `body` | optional field | the program text |
| `members` | optional field | the records the program runs, as an ordered array of objects with plan_id and plan_revision_id, an exact revision of a plan or research record in the program's group; on revise, the current manifest when omitted. Each member's execution_order is its list position, assigned on every write and refused as an input; a plan or research record created into the group joins as the last member, and `scope program reorder` moves them |

Example: `kaizen.py scope program create --input_json request.json --output_json`
