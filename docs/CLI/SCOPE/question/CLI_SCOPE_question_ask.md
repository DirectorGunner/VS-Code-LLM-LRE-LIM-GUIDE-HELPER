# kaizen.py scope question ask

[Area index and available verbs](CLI_SCOPE_question.md).

Records a scope question asked of a goal, program, plan or research record, pinning that record's current revision. Use when specification work needs a decision from the user, so the question and later its answer stay attached to the record.

Usage: `kaizen.py scope question ask [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `expected_record_revision_id` | required field | the current revision id of the goal, program, plan or research record the question is asked of, read from that area's `return` verb |
| `record_id` | required field | the goal, program, plan or research record this question concerns |
| `question` | required field | the question text |

Example: `kaizen.py scope question ask --input_json request.json --output_json`
