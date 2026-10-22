# kaizen.py improve retrospective revise

[Area index and available verbs](CLI_IMPROVE_retrospective.md).

Appends the next version of a retrospective with new notes, hypotheses or proposed changes, leaving one current version. Use when a retrospective's thinking moves on.

Usage: `kaizen.py improve retrospective revise [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `--id` | flag | ID of the record to read or change |
| `notes` | required field | what the retrospective has worked out so far |
| `hypotheses` | optional field | a list of statements, each unverified and carrying no verdict; omit it while none are formed |
| `proposed_changes` | optional field | a list of changes worth considering; omit it while none are formed |

Example: `kaizen.py improve retrospective revise --id ret_... --input_json request.json --output_json`
