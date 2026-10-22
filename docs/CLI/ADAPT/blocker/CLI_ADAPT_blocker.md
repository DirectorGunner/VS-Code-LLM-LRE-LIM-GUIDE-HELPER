# kaizen.py adapt blocker

Blockers on the owning plan's work: `create` opens one when something in the codebase stops the task, and `resolve`, `reopen`, and `supersede` move it as the work changes. A blocker is repaired in the codebase and never enters the lesson pipeline.

Open a verb page for its complete command reference.

| Verb | Purpose | Open |
| --- | --- | --- |
| `search` | Finds blockers by text, or lists every blocker in order. Use before opening a blocker, to check whether the codebase problem is already recorded, or when picking up blocked work. | [CLI_ADAPT_blocker_search.md](CLI_ADAPT_blocker_search.md) |
| `return` | Returns one blocker by id with its task, category, state and events. Use when a search row, a situation report or a task names a blocker and its detail is needed. | [CLI_ADAPT_blocker_return.md](CLI_ADAPT_blocker_return.md) |
| `create` | Opens a blocker on a task revision when something in the codebase stops the task. Use when work cannot continue because of a defect, a missing piece or a failing dependency in the code; a problem with an AI model's own performance is a LEARNING instead, and a blocker is repaired in the codebase. | [CLI_ADAPT_blocker_create.md](CLI_ADAPT_blocker_create.md) |
| `resolve` | Resolves the current occurrence of a blocker with the reason; a terminal_failure blocker also needs the investigation's evaluation_id and the newest event seen, other categories keep their existing resolution authority, and findings alone never resolve one. Use when the codebase problem that stopped a task has been fixed and verified. | [CLI_ADAPT_blocker_resolve.md](CLI_ADAPT_blocker_resolve.md) |
| `reopen` | Reopens a blocker after it was resolved or superseded, with the reason, guarded by the newest blocker event seen. Use when the codebase problem it recorded comes back or its fix proves incomplete. | [CLI_ADAPT_blocker_reopen.md](CLI_ADAPT_blocker_reopen.md) |
| `supersede` | Marks a blocker superseded with the reason, guarded by the newest blocker event seen. Use when a newer blocker or changed work replaces the problem it described. | [CLI_ADAPT_blocker_supersede.md](CLI_ADAPT_blocker_supersede.md) |
