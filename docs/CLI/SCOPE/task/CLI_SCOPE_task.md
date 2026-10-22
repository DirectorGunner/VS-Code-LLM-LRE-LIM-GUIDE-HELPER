# kaizen.py scope task

The smallest independently executable and verifiable unit that produces one bounded outcome for exactly one owning plan. It can contain inseparable atomic actions. A plan runs its tasks in the order they are created, and `scope plan task_reorder` changes that order. `scope task revise` revises a task from a TASK_REVISION_<yyyyMMddHHmmss>.json file in its plan's work folder, `scope task delete` removes a task that is neither completed nor abandoned from its plan, and `adapt task abandon` closes one with a reason.

Open a verb page for its complete command reference.

| Verb | Purpose | Open |
| --- | --- | --- |
| `search` | Finds tasks by text, or lists the tasks of one plan or research record with --plan. Use when locating a task before revising, deleting or reordering it. | [CLI_SCOPE_task_search.md](CLI_SCOPE_task_search.md) |
| `return` | Returns one task by id with its action, target, body, state and current revision id. Use when revising a task or checking what it records. | [CLI_SCOPE_task_return.md](CLI_SCOPE_task_return.md) |
| `create` | Adds one task to the end of a plan or research record from a TASK_CREATE file in its work folder: title, summary, action, target, and destination for a move. Use when a plan needs work it does not yet list, before that work is done. | [CLI_SCOPE_task_create.md](CLI_SCOPE_task_create.md) |
| `revise` | Writes a task's next revision from a TASK_REVISION file in its plan's work folder and returns the task to ready, whatever its state; the plan then follows its tasks. Use when a task's text, action, target or destination must change, or completed work must be redone. With --batch it revises many tasks from one TASK_REVISION_<yyyyMMddHHmmss>.jsonl file directly in the work folder of the plan that holds every line's task, one request per line with its task_id, used once like a single request file. | [CLI_SCOPE_task_revise.md](CLI_SCOPE_task_revise.md) |
| `delete` | Removes a task that is neither completed nor abandoned from its plan, guarded by the plan's current revision id. Use when a ready task was created in error; a task whose work is no longer needed is abandoned with `adapt task abandon` instead. | [CLI_SCOPE_task_delete.md](CLI_SCOPE_task_delete.md) |
| `rehash` | Restamps a task's stored revision digests from its stored content; no plan or program changes. Use when a task's content_hash_verified reads false while its content is right. | [CLI_SCOPE_task_rehash.md](CLI_SCOPE_task_rehash.md) |
