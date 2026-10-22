# kaizen.py scope question revise

[Area index and available verbs](CLI_SCOPE_question.md).

Rewords a scope question, or supersedes it with a reason, guarded by the record revision and the question's content hash. Use when a question was asked badly or no longer applies.

Usage: `kaizen.py scope question revise [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `--id` | flag | ID of the record to read or change |
| `expected_record_revision_id` | required field | the current revision id of the goal, program, plan or research record the question is asked of, read from that area's `return` verb |
| `expected_content_hash` | required field | the current question content hash |
| `question` | optional field | the new question text |
| `supersede_reason` | optional field | why the question is superseded; exclusive with question |

Example: `kaizen.py scope question revise --id pqa_... --input_json request.json --output_json`
