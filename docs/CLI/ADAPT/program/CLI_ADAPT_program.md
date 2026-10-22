# kaizen.py adapt program

Program execution names the program ID. `resume` derives the next ready member and its next ready task from record states and returns the newest checkpoint note, `checkpoint` records that note, and `discover` lists a plan group's records and its program.

The program's state follows its members: progressing once the first leaves ready, implemented once none is ready or progressing and at least one is implemented or completed, and abandoned when every one is abandoned. `complete` follows implemented, on the owner's recorded approval when the program switch is true, and `abandon` abandons the program, every ready or progressing member and each such member's ready tasks in one transaction, with one reason. A revision returns the program to progressing when a member has left ready and to ready otherwise, returning what its abandonment abandoned.

Open a verb page for its complete command reference.

| Verb | Purpose | Open |
| --- | --- | --- |
| `search` | Finds programs by text, or lists every program in order. Use when locating the program a piece of work belongs to. | [CLI_ADAPT_program_search.md](CLI_ADAPT_program_search.md) |
| `return` | Returns one program by id with its state, members and current revision id. Use when the full program record or its revision id is needed. | [CLI_ADAPT_program_return.md](CLI_ADAPT_program_return.md) |
| `resume` | Derives a program's next ready member and that member's next ready task from record states, and returns the newest checkpoint note. Use when starting or returning to a program's execution. | [CLI_ADAPT_program_resume.md](CLI_ADAPT_program_resume.md) |
| `checkpoint` | Records a program's resume note, what a returning session needs to know first, at most 8192 UTF-8 bytes, guarded by the checkpoint last seen. Use at a stopping point in a program, before a session ends or compacts, so the next session resumes correctly. | [CLI_ADAPT_program_checkpoint.md](CLI_ADAPT_program_checkpoint.md) |
| `discover` | Lists a plan group's plan and research records and the program that holds them. Use when a plan group id is known and its program or sibling records are needed. | [CLI_ADAPT_program_discover.md](CLI_ADAPT_program_discover.md) |
| `complete` | Moves an implemented program to completed, on the owner's recorded approval when the program switch requires it. Use when every member is finished and the program's outcome is accepted. | [CLI_ADAPT_program_complete.md](CLI_ADAPT_program_complete.md) |
| `abandon` | Abandons a program, every ready or progressing member and each such member's ready tasks in one transaction, with one reason. A revision of the program afterwards returns it to progressing or ready, returning what its abandonment abandoned. Use when the owner drops the program or it can no longer proceed. | [CLI_ADAPT_program_abandon.md](CLI_ADAPT_program_abandon.md) |
