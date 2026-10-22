# kaizen.py scope research

Research is the plan type that defines part of a specification. A research record owns an ordered set of tasks, which include developing and answering questions, acquiring and assessing sources, and intake, and it may carry limited code edits for tests and trials. It executes alone or as a member of a program.

`create` authors a research record and `revise` writes its next revision; `scope plan task_reorder` moves its ready tasks after a named task or first. Its states are those of a plan: `adapt research resume` reads its current work, the record's state follows its tasks, `complete` follows implemented, on the owner's recorded approval when the research switch is true, and `abandon` abandons the record and every ready task with one reason. `create` requires doctrine_ids, the display ids of at least one published rule or definition the work follows, and `revise` replaces the list.

Open a verb page for its complete command reference.

| Verb | Purpose | Open |
| --- | --- | --- |
| `search` | Finds research records by text, or lists every one in order. Use when locating existing research before creating more. | [CLI_SCOPE_research_search.md](CLI_SCOPE_research_search.md) |
| `return` | Returns one research record by id with its body, tasks in order, current revision id and doctrine ids, shown as display ids or, with --permids, as permanent ids. Use when reading what the research establishes or its revision id before revising it. | [CLI_SCOPE_research_return.md](CLI_SCOPE_research_return.md) |
| `create` | Creates a research record in two calls: --initialize allocates its work folder, then the PLAN_INITIALIZE.json and TASKLIST.json written there create it with its ordered tasks, such as questions, source acquisition and assessment, and intake, and the published rules and definitions it follows. Use when part of a specification must be established before planning the work. | [CLI_SCOPE_research_create.md](CLI_SCOPE_research_create.md) |
| `revise` | Revises a research record from a PLAN_REVISION file, or its whole task list from a TASKLIST_REVISION file, in its work folder, or replaces its doctrine ids with --doctrine_ids. Use when the research's text, group, bindings, design specification, rules followed or task list must change. | [CLI_SCOPE_research_revise.md](CLI_SCOPE_research_revise.md) |
| `rehash` | Restamps a research record's stored revision digests from its stored content, and those of every program pinning a restamped revision; approvals anchored at a restamped digest go stale. Use when its content_hash_verified reads false while its content is right. | [CLI_SCOPE_research_rehash.md](CLI_SCOPE_research_rehash.md) |
