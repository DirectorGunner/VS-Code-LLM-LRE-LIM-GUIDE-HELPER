# kaizen.py verify delegation record

[Area index and available verbs](CLI_VERIFY_delegation.md).

Records the parent's review of a delegated result, bound to the exact request, result and checked files, with its conclusion, findings and remedies; the command does not execute the named checks. Use after running a delegation's required checks and saving their evidence files, so that `verify delegation check` can pass the result.

Usage: `kaizen.py verify delegation record [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `summary` | required field | a concise description of the recorded evidence |
| `review` | required field | the exact structured delegation-review object with assignment and evidence bindings |
| `conclusion` | optional field | the evidence decision; EVIDENCE_RECORDED when omitted |
| `body` | optional field | supporting detail for the record |
| `findings` | optional field | the findings supported by the evidence |
| `remedies` | optional field | actions addressing the findings |
| `evidence_paths` | optional field | repository paths of the files the decision rests on, each read, hashed and recorded when the receipt is written |

Example: `kaizen.py verify delegation record --input_json request.json --output_json`
