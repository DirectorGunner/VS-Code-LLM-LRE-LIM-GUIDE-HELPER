# kaizen.py adapt blocker reopen

[Area index and available verbs](CLI_ADAPT_blocker.md).

Reopens a blocker after it was resolved or superseded, with the reason, guarded by the newest blocker event seen. Use when the codebase problem it recorded comes back or its fix proves incomplete.

Usage: `kaizen.py adapt blocker reopen [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `--id` | flag | ID of the record to read or change |
| `--set` | flag | repeatable key=value pair, declared only by effect leaves whose payload is scalar-only and all-string; mutually exclusive with --input_json |
| `expected_state` | required field | open\|resolved\|superseded; the state the blocker is expected to be in. Accepted values: open \| resolved \| superseded. |
| `summary` | required field | why the transition happens |
| `expected_event_id` | optional field | the newest blocker event the caller has seen; a newer event refuses the transition |

Example: `kaizen.py adapt blocker reopen --id blk_... --input_json request.json --output_json`
