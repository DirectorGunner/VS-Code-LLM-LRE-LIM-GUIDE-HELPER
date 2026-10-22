# kaizen.py manage provider_session

Observed third-party transcripts and logical campaign sessions. `register` imports a transcript, `group` moves verified transcripts into campaign-only evidence under one campaign including restarts, `separate` previews or applies relocation of existing campaign memberships, `check` reports logical totals, transcript_totals, drift, and timelines, and `reconcile` imports appended source bytes.

Open a verb page for its complete command reference.

| Verb | Purpose | Open |
| --- | --- | --- |
| `search` | Finds imported provider sessions whose records contain text, or lists the most recent logical sessions, optionally by state or provider. Use when looking for the session in which something happened. | [CLI_MANAGE_provider_session_search.md](CLI_MANAGE_provider_session_search.md) |
| `register` | Imports one Claude Code or Codex transcript file, the only way a transcript enters the records, optionally into an existing campaign group. Use when a provider session must be kept as evidence. | [CLI_MANAGE_provider_session_register.md](CLI_MANAGE_provider_session_register.md) |
| `group` | Previews, or with apply true writes in one transaction, a logical campaign session that groups already imported transcripts, restarts included, under one campaign as campaign-only evidence. Use when several transcripts belong to one campaign's run. | [CLI_MANAGE_provider_session_group.md](CLI_MANAGE_provider_session_group.md) |
| `separate` | Previews, or with apply true and the preview's digest applies, the relocation of existing campaign memberships into separate campaign evidence. Use when campaign transcripts recorded as ordinary sessions must move into campaign-only evidence. | [CLI_MANAGE_provider_session_separate.md](CLI_MANAGE_provider_session_separate.md) |
| `check` | Reports imported provider transcripts and logical campaign sessions: one or more by id, the most recent, totals, drift between the control database and the transcripts, or one session's timeline. Use when reviewing what a Claude Code or Codex session recorded. | [CLI_MANAGE_provider_session_check.md](CLI_MANAGE_provider_session_check.md) |
| `reconcile` | Imports the bytes appended to one registered transcript, or to every registered one, optionally of one provider. Use after a registered session continued, to bring its record up to date. | [CLI_MANAGE_provider_session_reconcile.md](CLI_MANAGE_provider_session_reconcile.md) |
