# kaizen.py scope question return

[Area index and available verbs](CLI_SCOPE_question.md).

Returns one scope question by id with its text, state, content hash and the record revision it is pinned to. Use when answering, revising or superseding a question needs its exact current form.

Usage: `kaizen.py scope question return [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--id` | flag | ID of the record to read or change |

Example: `kaizen.py scope question return --id pqa_... --output_json`
