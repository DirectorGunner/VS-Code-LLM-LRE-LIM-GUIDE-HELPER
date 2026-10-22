# kaizen.py scope question

Scope questions raised during specification, asked of a goal, a program, a plan or a research record: ask and revise. `ask` names the record as record_id and pins its current revision; `search` lists the questions asked of one record. Answers are their own records under the `answer` area.

Open a verb page for its complete command reference.

| Verb | Purpose | Open |
| --- | --- | --- |
| `search` | Lists the questions asked of one goal, program, plan or research record, or finds questions by text or state. Use when reviewing what is still open on a record before scoping further. | [CLI_SCOPE_question_search.md](CLI_SCOPE_question_search.md) |
| `return` | Returns one scope question by id with its text, state, content hash and the record revision it is pinned to. Use when answering, revising or superseding a question needs its exact current form. | [CLI_SCOPE_question_return.md](CLI_SCOPE_question_return.md) |
| `ask` | Records a scope question asked of a goal, program, plan or research record, pinning that record's current revision. Use when specification work needs a decision from the user, so the question and later its answer stay attached to the record. | [CLI_SCOPE_question_ask.md](CLI_SCOPE_question_ask.md) |
| `revise` | Rewords a scope question, or supersedes it with a reason, guarded by the record revision and the question's content hash. Use when a question was asked badly or no longer applies. | [CLI_SCOPE_question_revise.md](CLI_SCOPE_question_revise.md) |
