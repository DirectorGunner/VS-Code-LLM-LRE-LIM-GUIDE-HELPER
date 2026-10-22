# kaizen.py manage provider_session search

[Area index and available verbs](CLI_MANAGE_provider_session.md).

Finds imported provider sessions whose records contain text, or lists the most recent logical sessions, optionally by state or provider. Use when looking for the session in which something happened.

Usage: `kaizen.py manage provider_session search [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--query` | flag | text to look for in imported record content; without it, the most recent logical sessions are listed |
| `--status` | flag | active\|sealed; keep only the sessions in this state. Accepted values: active \| sealed. |
| `--provider` | flag | claude\|codex; selects which provider plane the command reads or writes |
| `--by_session_id` | flag | exact source session or logical group id to search |
| `--limit` | flag | most rows returned; each leaf's own default when omitted |

Example: `kaizen.py manage provider_session search --query "vector funnel" --status sealed --limit 20 --output_json`
