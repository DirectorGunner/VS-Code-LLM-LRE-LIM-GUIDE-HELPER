# kaizen.py adapt plan

Plan execution uses an explicit plan ID. `resume` reads the plan's current work. The plan's state follows its tasks: progressing once the first is completed or abandoned, implemented once every one is completed or abandoned with at least one completed, and abandoned when every one is abandoned. `complete` follows implemented, on the owner's recorded approval when the plan switch is true, and `abandon` abandons the plan and every ready task with one reason. A revision returns the plan to progressing when a task under it is completed or abandoned and to ready otherwise, returning the tasks its abandonment abandoned; tasks abandoned separately keep their state. A research record is executed by `adapt research`.

Open a verb page for its complete command reference.

| Verb | Purpose | Open |
| --- | --- | --- |
| `search` | Finds plans by text, or lists every plan in order. Use when locating the plan a piece of work belongs to. | [CLI_ADAPT_plan_search.md](CLI_ADAPT_plan_search.md) |
| `return` | Returns one plan by id with its state, current revision id, tasks and doctrine ids, shown as display ids or, with --permids, as permanent ids. Use when the full plan is needed, or its revision id before completing a task or revising the plan. | [CLI_ADAPT_plan_return.md](CLI_ADAPT_plan_return.md) |
| `resume` | Reads a plan's current work: its state and its next ready tasks. Use when starting or returning to a plan's execution, to know what to do next. | [CLI_ADAPT_plan_resume.md](CLI_ADAPT_plan_resume.md) |
| `complete` | Moves an implemented plan to completed, on the owner's recorded approval when the plan switch requires it. Use when every task is completed or abandoned and the plan's outcome is accepted. | [CLI_ADAPT_plan_complete.md](CLI_ADAPT_plan_complete.md) |
| `abandon` | Abandons a plan and every ready task with one reason. A revision of the plan afterwards returns it to progressing or ready, returning the tasks its abandonment abandoned; tasks abandoned separately keep their state. Use when the owner drops the plan or its work can no longer proceed. | [CLI_ADAPT_plan_abandon.md](CLI_ADAPT_plan_abandon.md) |
