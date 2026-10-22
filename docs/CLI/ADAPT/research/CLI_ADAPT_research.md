# kaizen.py adapt research

Research execution uses an explicit research record ID. Research is the plan type that defines part of a specification: its tasks include developing and answering questions, acquiring and assessing sources, and intake, and it may carry limited code edits for tests and trials.

`resume` reads the record's current work. The record's state follows its tasks: progressing once the first is completed or abandoned, implemented once every one is completed or abandoned with at least one completed, and abandoned when every one is abandoned. `complete` follows implemented, on the owner's recorded approval when the research switch is true, and `abandon` abandons the record and every ready task with one reason. A revision returns the record to progressing when a task under it is completed or abandoned and to ready otherwise, returning the tasks its abandonment abandoned.

Open a verb page for its complete command reference.

| Verb | Purpose | Open |
| --- | --- | --- |
| `search` | Finds research records by text, or lists every one in order. Use when looking for research on a subject, or the record a research task belongs to. | [CLI_ADAPT_research_search.md](CLI_ADAPT_research_search.md) |
| `return` | Returns one research record by id with its state, current revision id, tasks and doctrine ids, shown as display ids or, with --permids, as permanent ids. Use when the full research record or its revision id is needed. | [CLI_ADAPT_research_return.md](CLI_ADAPT_research_return.md) |
| `resume` | Reads a research record's current work: its state and its next ready tasks, such as questions to answer, sources to acquire and assess, and intake. Use when starting or returning to research execution. | [CLI_ADAPT_research_resume.md](CLI_ADAPT_research_resume.md) |
| `complete` | Moves an implemented research record to completed, on the owner's recorded approval when its switch requires it. Use when every research task is finished and its findings are accepted. | [CLI_ADAPT_research_complete.md](CLI_ADAPT_research_complete.md) |
| `abandon` | Abandons a research record and every ready task with one reason. A revision of the record afterwards returns it to progressing or ready, returning the tasks its abandonment abandoned. Use when the research is dropped or can no longer proceed. | [CLI_ADAPT_research_abandon.md](CLI_ADAPT_research_abandon.md) |
