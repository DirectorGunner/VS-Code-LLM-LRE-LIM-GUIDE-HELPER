# kaizen.py adapt learning

LEARNING records, the observed AI model performance problem with its write-once evidence. `revise` changes the text, category, priority, and status. Sufficient research promotes one into a LEARNED. A problem in the codebase is not a LEARNING, it is a blocker.

Open a verb page for its complete command reference.

| Verb | Purpose | Open |
| --- | --- | --- |
| `search` | Finds LEARNING records by text or status. Use before recording a model performance problem, to find an existing record it repeats, or when reviewing the open lessons. | [CLI_ADAPT_learning_search.md](CLI_ADAPT_learning_search.md) |
| `return` | Returns one LEARNING by id with its evidence, category, priority and status. Use when a search row or a report names a LEARNING and its detail is needed. | [CLI_ADAPT_learning_return.md](CLI_ADAPT_learning_return.md) |
| `create` | Records a LEARNING: an observed AI model performance problem with its write-once evidence, such as the command that surfaced it, the exit code, an error excerpt and the reproduction steps. Use when a model, the working one included, made a mistake worth preventing; a problem in the codebase is a blocker instead. | [CLI_ADAPT_learning_create.md](CLI_ADAPT_learning_create.md) |
| `revise` | Changes a LEARNING's text, category, priority or status while its evidence stays as recorded. Use when the description of an observed model problem needs correcting or its triage changes. | [CLI_ADAPT_learning_revise.md](CLI_ADAPT_learning_revise.md) |
