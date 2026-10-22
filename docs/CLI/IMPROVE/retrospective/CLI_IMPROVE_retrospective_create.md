# kaizen.py improve retrospective create

[Area index and available verbs](CLI_IMPROVE_retrospective.md).

Opens a retrospective on the record it is about: notes on what has been worked out so far, with optional unverified hypotheses and proposed changes. Use when figuring out why something happened or how a process could improve; a report of what was done belongs to `manage report`.

Usage: `kaizen.py improve retrospective create [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `anchor` | required field | the record the retrospective is about |
| `notes` | required field | what the retrospective has worked out so far |
| `hypotheses` | optional field | a list of statements, each unverified and carrying no verdict; omit it while none are formed |
| `proposed_changes` | optional field | a list of changes worth considering; omit it while none are formed |

Example: `kaizen.py improve retrospective create --input_json request.json --output_json`
