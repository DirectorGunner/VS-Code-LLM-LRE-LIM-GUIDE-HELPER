# kaizen.py adapt task

Task commands name the task ID. `complete` and `abandon` name it with the revision IDs `adapt task return` and `scope plan return` answer, and `scope task revise` is the revising verb.

Open a verb page for its complete command reference.

| Verb | Purpose | Open |
| --- | --- | --- |
| `search` | Finds tasks by text, or lists the tasks of one plan or research record with --plan, in their order; --status keeps one state's tasks, such as the next ready ones, filtered before --limit counts them. Use when locating a task, finding the next ready tasks, or reviewing a plan's task list. | [CLI_ADAPT_task_search.md](CLI_ADAPT_task_search.md) |
| `return` | Returns one task by id with its action, target, body, state and current revision id. Use before doing or completing a task, to read exactly what it requires. | [CLI_ADAPT_task_return.md](CLI_ADAPT_task_return.md) |
| `complete` | Completes one task after checking its declared action against the file system: a created target exists, an edited target's hash changed, a moved target sits at its destination, and a delete target first moves into the plan folder's recycle/. Use right after doing a task's work, with its revision id and its plan's revision id. | [CLI_ADAPT_task_complete.md](CLI_ADAPT_task_complete.md) |
| `abandon` | Abandons one task with the reason, given its revision id and its plan's revision id. Use when a task's work is no longer needed or other tasks replace it. | [CLI_ADAPT_task_abandon.md](CLI_ADAPT_task_abandon.md) |
