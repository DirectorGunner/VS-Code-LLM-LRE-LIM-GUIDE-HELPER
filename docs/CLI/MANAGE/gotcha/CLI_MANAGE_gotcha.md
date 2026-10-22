# kaizen.py manage gotcha

GOTCHA records, the last rung of the lesson pipeline: `create` promotes a LEARNED, and `create` and `revise` each proceed only with the project owner's explicit permission, confirmed at a prompt. `purge` deletes on the owner's instruction.

Open a verb page for its complete command reference.

| Verb | Purpose | Open |
| --- | --- | --- |
| `search` | Finds GOTCHAs by text or exact state, or lists every one in order. Use when reviewing the lessons that guard work or finding one to revise. | [CLI_MANAGE_gotcha_search.md](CLI_MANAGE_gotcha_search.md) |
| `return` | Returns one GOTCHA by id with its lesson and status. Use when a search row or a report names a GOTCHA and its full text is needed. | [CLI_MANAGE_gotcha_return.md](CLI_MANAGE_gotcha_return.md) |
| `create` | Promotes a LEARNED lesson to a GOTCHA with a title, summary, body and optional fix plan, only after the owner confirms permission at a prompt. Use when the owner decides a validated lesson must guard future work. | [CLI_MANAGE_gotcha_create.md](CLI_MANAGE_gotcha_create.md) |
| `revise` | Changes a GOTCHA's status, summary, body or fix plan, only after the owner confirms permission at a prompt. Use when the owner resolves, supersedes or rewords a GOTCHA. | [CLI_MANAGE_gotcha_revise.md](CLI_MANAGE_gotcha_revise.md) |
| `purge` | Deletes the named GOTCHAs with their revisions and session attachments, without a backup. Use only when the owner asks for those GOTCHAs to be removed. | [CLI_MANAGE_gotcha_purge.md](CLI_MANAGE_gotcha_purge.md) |
