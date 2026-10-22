# kaizen.py verify learned create

[Area index and available verbs](CLI_VERIFY_learned.md).

Promotes a LEARNING to a LEARNED lesson once research has established its root cause, recording that cause, the explanation the evidence rules out, and the files that tell the two apart, each read and hashed at promotion. Use when a model performance problem's cause is proven; the lesson then waits for the owner and becomes a GOTCHA only on their word.

Usage: `kaizen.py verify learned create [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `learning_id` | required field | the LEARNING the lesson is promoted from |
| `root_cause` | required field | the root cause the research established, in one paragraph |
| `rejected_alternative` | required field | the explanation the evidence rules out |
| `evidence_paths` | required field | the repository paths of the files that prove the root cause, as an array; each is read and hashed at promotion |
| `title` | optional field | one-line lesson name; a fixed name when omitted |
| `summary` | optional field | the lesson in one paragraph; the root cause when omitted |
| `body` | optional field | the lesson text; the root cause and the rejected alternative when omitted |

Example: `kaizen.py verify learned create --input_json request.json --output_json`
