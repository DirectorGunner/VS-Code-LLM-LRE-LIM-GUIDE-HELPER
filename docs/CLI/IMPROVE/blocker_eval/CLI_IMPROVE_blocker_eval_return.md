# kaizen.py improve blocker_eval return

[Area index and available verbs](CLI_IMPROVE_blocker_eval.md).

Returns one blocker investigation by id with its question, method, observations, findings, limitations, subjects and evidence. Use when resolving a blocker or reviewing why it was cleared.

Usage: `kaizen.py improve blocker_eval return [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--id` | flag | ID of the record to read or change |

Example: `kaizen.py improve blocker_eval return --id bev_... --output_json`
