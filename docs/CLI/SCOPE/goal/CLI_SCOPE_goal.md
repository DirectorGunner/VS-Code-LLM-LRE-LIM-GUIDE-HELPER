# kaizen.py scope goal

A durable, scoped statement of user intent and acceptance criteria whose record enumerates the research, plans, and programs its work consists of, independently of any session. `create` and `revise` take work_ids, the ids of those records, each of which must exist; a goal's state follows them, and nothing below a goal knows the goal.

Open a verb page for its complete command reference.

| Verb | Purpose | Open |
| --- | --- | --- |
| `search` | Finds goals by text, or lists every goal in order. Use when locating an existing goal before creating one or linking work to it. | [CLI_SCOPE_goal_search.md](CLI_SCOPE_goal_search.md) |
| `return` | Returns one goal by id with its statement, scope, assumptions, acceptance criteria, listed work and current revision id. Use when the goal's exact intent or its revision id is needed. | [CLI_SCOPE_goal_return.md](CLI_SCOPE_goal_return.md) |
| `create` | Creates a goal: a durable statement of user intent, with optional scope, assumptions and acceptance criteria, listing the plans, programs and research records its work consists of. Use when the user states an outcome that spans one or more plans and should outlive any session. | [CLI_SCOPE_goal_create.md](CLI_SCOPE_goal_create.md) |
| `revise` | Revises a goal's text, scope, assumptions, acceptance criteria or listed work, guarded by its current revision id. Use when the user's intent changes or new plans, programs or research records join the goal. | [CLI_SCOPE_goal_revise.md](CLI_SCOPE_goal_revise.md) |
