# kaizen.py manage kaizen_session

The Kaizen-driven conversation chain: `check` reads state, timelines, and counts with zero processes; `mutate` sets only the caller-owned states and ratings.

Open a verb page for its complete command reference.

| Verb | Purpose | Open |
| --- | --- | --- |
| `search` | Finds Kaizen sessions whose message text matches, newest first, or lists the most recent, optionally by state or harness. Use when looking for the session in which something was said or done. | [CLI_MANAGE_kaizen_session_search.md](CLI_MANAGE_kaizen_session_search.md) |
| `check` | Reads Kaizen-driven conversation sessions without starting a process: one or more by id, those bound to a task, the most recent, counts only, or one session's timeline, optionally by state. Use when reviewing a session's state, records or order. | [CLI_MANAGE_kaizen_session_check.md](CLI_MANAGE_kaizen_session_check.md) |
| `mutate` | Sets the owner-settable columns of one Kaizen session: its state to closed or canceled, or its rating. Use when the owner closes, cancels or rates a session. | [CLI_MANAGE_kaizen_session_mutate.md](CLI_MANAGE_kaizen_session_mutate.md) |
