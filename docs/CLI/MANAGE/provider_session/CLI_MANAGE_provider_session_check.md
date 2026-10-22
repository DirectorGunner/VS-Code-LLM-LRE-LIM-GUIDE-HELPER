# kaizen.py manage provider_session check

[Area index and available verbs](CLI_MANAGE_provider_session.md).

Reports imported provider transcripts and logical campaign sessions: one or more by id, the most recent, totals, drift between the control database and the transcripts, or one session's timeline. Use when reviewing what a Claude Code or Codex session recorded.

Usage: `kaizen.py manage provider_session check [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--by_session_id` | flag | exact source session or logical group id, or a comma list of at most 42 |
| `--list_recent` | flag | number of most recent sessions to list, newest first |
| `--provider` | flag | claude\|codex; selects which provider plane the command reads or writes |
| `--drift` | flag | report where the control database and the provider transcripts disagree |
| `--total` | flag | report logical session totals and separate transcript_totals |
| `--in_state` | flag | filter by session state (provider_session: active\|sealed; kaizen_session: open\|closed\|canceled\|failed). Accepted values: active \| sealed. |
| `--timeline` | flag | with --by_session_id, reconstruct that session's record order |

Example: `kaizen.py manage provider_session check --drift --provider codex --output_json`
