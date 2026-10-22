# kaizen.py manage harness

The durable registry of control surfaces able to own a conversation loop. `reconcile` is the registry's only writer. `status` returns the harness status: doctrine drift, the defining documents whose bytes no longer match the served doctrine sync, and the waiting work as counts of ready goals, programs, and plans, active LEARNING, LEARNED, and GOTCHA records, and open blockers, in one read that writes nothing. A section flag expands its count to the waiting records as id and title, and the flags combine.

Open a verb page for its complete command reference.

| Verb | Purpose | Open |
| --- | --- | --- |
| `search` | Finds registered harnesses by text, or lists them in order. Use when looking up which harnesses are registered. | [CLI_MANAGE_harness_search.md](CLI_MANAGE_harness_search.md) |
| `return` | Returns one registered harness by id with its measured facts. Use when a harness's recorded version or capabilities are needed. | [CLI_MANAGE_harness_return.md](CLI_MANAGE_harness_return.md) |
| `reconcile` | Probes every known control surface able to own a conversation loop, such as Kaizen, Claude Code and Codex, and records its measured facts; it is the harness registry's only writer. Use after installing or updating a harness. | [CLI_MANAGE_harness_reconcile.md](CLI_MANAGE_harness_reconcile.md) |
| `status` | Reports doctrine drift, the defining documents whose bytes no longer match the served doctrine, the language pack files whose texts fall back to English or to their canonical names and the keys no pack file declares, and the waiting work as counts of ready goals, programs and plans, active lessons and open blockers, in one read that writes no record; a section flag lists that section's records. Use at session start and whenever deciding what to work on next. | [CLI_MANAGE_harness_status.md](CLI_MANAGE_harness_status.md) |
