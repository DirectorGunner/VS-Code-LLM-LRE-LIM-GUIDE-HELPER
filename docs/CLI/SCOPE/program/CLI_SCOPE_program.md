# kaizen.py scope program

A record of its own whose content is the ordered execution manifest of the exact plan and research records of one plan group, kept per revision. Every member is an exact pinned plan revision, and members are an ordered array: a member's execution_order is its position in the list written, never an input, and `reorder` moves the members.

Open a verb page for its complete command reference.

| Verb | Purpose | Open |
| --- | --- | --- |
| `search` | Finds programs by text, or lists every program in order. Use when locating an existing program before creating one. | [CLI_SCOPE_program_search.md](CLI_SCOPE_program_search.md) |
| `return` | Returns one program by id with its text, members in run order with their pinned revisions, and current revision id. Use when reading the program's manifest or its revision id before revising it. | [CLI_SCOPE_program_return.md](CLI_SCOPE_program_return.md) |
| `create` | Creates a program: the ordered execution manifest of a plan group's plan and research records, each pinned at an exact revision. Use when several plans or research records must run in a set order as one body of work. | [CLI_SCOPE_program_create.md](CLI_SCOPE_program_create.md) |
| `revise` | Revises a program's text or its member manifest, guarded by its current revision id. Use when the program's description changes or a member must be pinned to a newer plan revision. | [CLI_SCOPE_program_revise.md](CLI_SCOPE_program_revise.md) |
| `reorder` | Sets a new run order for every member of a program, given each member plan id once, each keeping its pinned revision. Use when the program's plans must run in a different order. | [CLI_SCOPE_program_reorder.md](CLI_SCOPE_program_reorder.md) |
| `rehash` | Restamps a program's stored revision digests and member manifest digests from its stored content; approvals anchored at a restamped digest go stale. Use when a program's content_hash_verified reads false while its content is right. | [CLI_SCOPE_program_rehash.md](CLI_SCOPE_program_rehash.md) |
