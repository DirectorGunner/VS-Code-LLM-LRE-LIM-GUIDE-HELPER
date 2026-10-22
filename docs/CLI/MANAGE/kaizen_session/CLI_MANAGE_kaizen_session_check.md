# kaizen.py manage kaizen_session check

[Area index and available verbs](CLI_MANAGE_kaizen_session.md).

Reads Kaizen-driven conversation sessions without starting a process: one or more by id, those bound to a task, the most recent, counts only, or one session's timeline, optionally by state. Use when reviewing a session's state, records or order.

Usage: `kaizen.py manage kaizen_session check [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--by_session_id` | flag | exact session id, or a comma list of at most 42 |
| `--by_task_id` | flag | exact task id; returns the sessions bound to it |
| `--list_recent` | flag | number of most recent sessions to list, newest first |
| `--total` | flag | report counts only |
| `--in_state` | flag | filter by session state (provider_session: active\|sealed; kaizen_session: open\|closed\|canceled\|failed). Accepted values: open \| closed \| canceled \| failed. |
| `--timeline` | flag | with --by_session_id, reconstruct that session's record order |

Example: `kaizen.py manage kaizen_session check --list_recent 10 --in_state open --output_json`
