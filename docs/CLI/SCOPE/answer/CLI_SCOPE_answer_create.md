# kaizen.py scope answer create

[Area index and available verbs](CLI_SCOPE_answer.md).

Saves the answer to one scope question, pinning the current revision of the goal, program, plan or research record it was asked of, with optional attribution to owner, model or joint, the session turn, and an evidence citation. Use when the user or the model answers a question raised during specification.

Use the question ID with --id and a JSON file containing {"answer": "Your answer"} with --input_json. The CLI resolves the owning record and validates the answer before saving it. Revision and content-hash guards are optional; supply them to reject changes since your read. Omitted guards bind the current question and owning record when the write begins. Answer attribution remains unrecorded unless answered_by is supplied. Evidence citations are optional and are checked when supplied.

Usage: `kaizen.py scope answer create [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `--id` | flag | ID of the record to read or change |
| `answer` | required field | nonblank answer text; the only required payload field |
| `expected_record_revision_id` | optional field | optional check against the owning record revision you read; omitted binds its current revision |
| `expected_content_hash` | optional field | optional check against the question content hash you read; omitted binds its current content |
| `answered_by` | optional field | owner, model, or joint; unrecorded when omitted. Accepted values: owner \| model \| joint. |
| `decision` | optional field | approved or rejected, when the answer carries the owner's decision. Accepted values: approved \| rejected. |
| `evidence_ref` | optional field | optional source citation: path[:line[-line]] [@edition] [#pincite], for example work/decision.txt:12; edition is a commit or ISO timestamp and pincite is a hexadecimal hash; omit when no source citation is available |
| `turn_id` | optional field | the session turn the answer was given in, when known |

Example: `kaizen.py scope answer create --id pqa_... --input_json request.json --output_json`
