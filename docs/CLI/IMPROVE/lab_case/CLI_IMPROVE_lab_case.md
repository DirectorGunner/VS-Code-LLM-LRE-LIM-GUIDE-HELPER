# kaizen.py improve lab_case

Cases owned by the improvement lab. Create a case, inspect it, or search its rubric; proposal judging remains on improve lab run.

Open a verb page for its complete command reference.

| Verb | Purpose | Open |
| --- | --- | --- |
| `search` | Finds lab cases by text or exact status, or lists every one in order. Use before creating a case, to find an existing one, or when choosing the cases a contract's variants must meet. | [CLI_IMPROVE_lab_case_search.md](CLI_IMPROVE_lab_case_search.md) |
| `return` | Returns one lab case by id with its category, scope, status, fixture path and expected behavior. Use when reading what a case expects before proposing or judging variants. | [CLI_IMPROVE_lab_case_return.md](CLI_IMPROVE_lab_case_return.md) |
| `create` | Records one lab case: a title and summary with an optional category, scope, status, fixture path and expected behavior as JSON, which `improve lab run` judges proposals against. Use when a task contract needs a concrete case its variants must handle. | [CLI_IMPROVE_lab_case_create.md](CLI_IMPROVE_lab_case_create.md) |
