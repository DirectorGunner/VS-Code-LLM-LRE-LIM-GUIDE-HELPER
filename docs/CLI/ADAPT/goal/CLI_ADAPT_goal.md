# kaizen.py adapt goal

Goal execution names the goal ID. `implement` records that every record the goal lists is completed or abandoned, `complete` follows implemented, on the owner's recorded approval when the goal switch is true, and `abandon` abandons the goal alone with a reason: nothing under a goal is abandoned with it. A revision of the goal, of a record it lists, or of work under that record returns the goal to ready unless the goal is abandoned.

Open a verb page for its complete command reference.

| Verb | Purpose | Open |
| --- | --- | --- |
| `search` | Finds goals by text, or lists every goal in order. Use when locating the goal a piece of work belongs to. | [CLI_ADAPT_goal_search.md](CLI_ADAPT_goal_search.md) |
| `return` | Returns one goal by id with its state, listed records and current revision id. Use when the full goal is needed, or its revision id before implementing, completing or abandoning it. | [CLI_ADAPT_goal_return.md](CLI_ADAPT_goal_return.md) |
| `implement` | Records that every record a goal lists is completed or abandoned, moving the goal to implemented. Use when the last program, plan or research record the goal lists has finished. | [CLI_ADAPT_goal_implement.md](CLI_ADAPT_goal_implement.md) |
| `complete` | Moves an implemented goal to completed, on the owner's recorded approval when the goal switch requires it. Use when every record the goal lists is finished and the goal's outcome is accepted. | [CLI_ADAPT_goal_complete.md](CLI_ADAPT_goal_complete.md) |
| `abandon` | Abandons a goal alone, with the reason; nothing under the goal is abandoned with it. Use when the owner drops the goal or it can no longer be met. | [CLI_ADAPT_goal_abandon.md](CLI_ADAPT_goal_abandon.md) |
