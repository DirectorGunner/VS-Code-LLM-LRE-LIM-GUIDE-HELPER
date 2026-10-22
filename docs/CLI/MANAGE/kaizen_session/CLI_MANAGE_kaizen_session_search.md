# kaizen.py manage kaizen_session search

[Area index and available verbs](CLI_MANAGE_kaizen_session.md).

Finds Kaizen sessions whose message text matches, newest first, or lists the most recent, optionally by state or harness. Use when looking for the session in which something was said or done.

Usage: `kaizen.py manage kaizen_session search [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--query` | flag | text to look for in session message text; without it, the most recent sessions are listed |
| `--status` | flag | open\|closed\|canceled\|failed; keep only the sessions in this state. Accepted values: open \| closed \| canceled \| failed. |
| `--by_session_id` | flag | exact session id, or a comma list of at most 42 |
| `--id` | flag | a harness id such as codex or claude; only the sessions that harness controlled are read |
| `--limit` | flag | most rows returned; each leaf's own default when omitted |

Example: `kaizen.py manage kaizen_session search --query "schema drift" --status open --limit 20 --output_json`
