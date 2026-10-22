# kaizen.py scope answer

Answers to scope questions: create against the question's ID, and revise. An answer pins the current revision of the goal, program, plan or research record the question was asked of, and records answered_by as owner, model, or joint, plus the session turn when known. `search` lists the answered questions of one record.

Open a verb page for its complete command reference.

| Verb | Purpose | Open |
| --- | --- | --- |
| `search` | Lists the answered questions of one goal, program, plan or research record, or finds answers by text. Use when reviewing the decisions already recorded for a record before scoping or delegating its work. | [CLI_SCOPE_answer_search.md](CLI_SCOPE_answer_search.md) |
| `return` | Returns one answer by its question's id with its text, attribution, pinned record revision and evidence. Use when a decision recorded during specification must be read exactly, such as before building on it. | [CLI_SCOPE_answer_return.md](CLI_SCOPE_answer_return.md) |
| `unanswered` | Lists every open question across all goals, programs, plans and research records, newest asked first, a page at a time in a terminal, or saves the newest or oldest of them as a Markdown report under generation/reports. Use when looking for decisions still owed before work can proceed. | [CLI_SCOPE_answer_unanswered.md](CLI_SCOPE_answer_unanswered.md) |
| `create` | Saves the answer to one scope question, pinning the current revision of the goal, program, plan or research record it was asked of, with optional attribution to owner, model or joint, the session turn, and an evidence citation. Use when the user or the model answers a question raised during specification. | [CLI_SCOPE_answer_create.md](CLI_SCOPE_answer_create.md) |
| `revise` | Replaces the recorded answer to one scope question, optionally guarded by the record revision and question content hash read. Use when the user changes a decision or an answer was recorded wrong. | [CLI_SCOPE_answer_revise.md](CLI_SCOPE_answer_revise.md) |
