# kaizen.py adapt blocker create

[Area index and available verbs](CLI_ADAPT_blocker.md).

Opens a blocker on a task revision when something in the codebase stops the task. Use when work cannot continue because of a defect, a missing piece or a failing dependency in the code; a problem with an AI model's own performance is a LEARNING instead, and a blocker is repaired in the codebase.

Usage: `kaizen.py adapt blocker create [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `--set` | flag | repeatable key=value pair, declared only by effect leaves whose payload is scalar-only and all-string; mutually exclusive with --input_json |
| `task_revision_id` | required field | the task revision the blocker stands on |
| `category` | required field | decision\|approval\|guidance\|dependency\|terminal_failure. Accepted values: decision \| approval \| guidance \| dependency \| terminal_failure. |
| `title` | required field | one-line blocker name |
| `summary` | required field | what blocks the work |
| `body` | optional field | detail beyond the summary |

Example: `kaizen.py adapt blocker create --input_json request.json --output_json`
