# kaizen.py adapt blocker resolve

[Area index and available verbs](CLI_ADAPT_blocker.md).

Resolves the current occurrence of a blocker with the reason; a terminal_failure blocker also needs the investigation's evaluation_id and the newest event seen, other categories keep their existing resolution authority, and findings alone never resolve one. Use when the codebase problem that stopped a task has been fixed and verified.

Usage: `kaizen.py adapt blocker resolve [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `--id` | flag | ID of the record to read or change |
| `--set` | flag | repeatable key=value pair, declared only by effect leaves whose payload is scalar-only and all-string; mutually exclusive with --input_json |
| `expected_state` | required field | open\|resolved\|superseded; the state the blocker is expected to be in. Accepted values: open \| resolved \| superseded. |
| `summary` | required field | why the transition happens |
| `expected_event_id` | optional field | the newest blocker event the caller has seen; a newer event refuses the transition |
| `evaluation_id` | optional field | the applicable investigation required to resolve a terminal failure |

Example: `kaizen.py adapt blocker resolve --id blk_... --input_json request.json --output_json`
