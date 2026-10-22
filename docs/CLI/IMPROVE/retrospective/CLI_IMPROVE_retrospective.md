# kaizen.py improve retrospective

The speculative process record: `create` opens one on the record it is about and `revise` appends the next version, leaving one current row. A retrospective is written to figure something out rather than to report, and it may hold none, one, or many hypotheses and proposed changes. Reporting what was done and observed belongs to `manage report`, and it opens nothing by itself: the goal the owner creates in Scope is what cites it.

Open a verb page for its complete command reference.

| Verb | Purpose | Open |
| --- | --- | --- |
| `search` | Finds retrospectives by text, or lists them in order. Use before opening a retrospective on a record, to continue an existing one instead of starting another. | [CLI_IMPROVE_retrospective_search.md](CLI_IMPROVE_retrospective_search.md) |
| `return` | Returns one retrospective by id with its anchor, notes, hypotheses and proposed changes. Use when continuing or reviewing a retrospective. | [CLI_IMPROVE_retrospective_return.md](CLI_IMPROVE_retrospective_return.md) |
| `create` | Opens a retrospective on the record it is about: notes on what has been worked out so far, with optional unverified hypotheses and proposed changes. Use when figuring out why something happened or how a process could improve; a report of what was done belongs to `manage report`. | [CLI_IMPROVE_retrospective_create.md](CLI_IMPROVE_retrospective_create.md) |
| `revise` | Appends the next version of a retrospective with new notes, hypotheses or proposed changes, leaving one current version. Use when a retrospective's thinking moves on. | [CLI_IMPROVE_retrospective_revise.md](CLI_IMPROVE_retrospective_revise.md) |
| `purge` | Deletes the named retrospectives without a backup; a version whose replacement is not named too is refused, so a chain is purged whole from the named version forward. Use only when the owner asks for those retrospectives to be removed. | [CLI_IMPROVE_retrospective_purge.md](CLI_IMPROVE_retrospective_purge.md) |
