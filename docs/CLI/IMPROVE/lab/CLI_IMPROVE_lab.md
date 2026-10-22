# kaizen.py improve lab

Improvement-lab experiments: propose, run inside a declared write surface, record.

Open a verb page for its complete command reference.

| Verb | Purpose | Open |
| --- | --- | --- |
| `search` | Lists lab proposals highest priority first, then oldest, with the owner's and the judge's verdicts, or those matching text or an exact status. Use when choosing which proposal to judge, decide or promote. | [CLI_IMPROVE_lab_search.md](CLI_IMPROVE_lab_search.md) |
| `return` | Returns one lab proposal by id with its variant text, the owner's verdict and priority, and the judge's suggested pair. Use when reviewing a proposal before recording a decision on it. | [CLI_IMPROVE_lab_return.md](CLI_IMPROVE_lab_return.md) |
| `propose` | Records a candidate variant for a task contract as an improvement proposal, at status proposed with no verdict or priority; nothing is applied. Use when an idea for doing a contract's task better should be judged against the lab's cases. | [CLI_IMPROVE_lab_propose.md](CLI_IMPROVE_lab_propose.md) |
| `run` | Asks the configured text backend to judge a contract's proposals against its lab cases, at most 50 or the given limit, optionally of one category, and stores one advisory yes or no per proposal with the strongest priority any case suggested. It never changes a proposal's status or the owner's verdict. Use after proposing variants for a contract, to get the judge's view before the owner decides. | [CLI_IMPROVE_lab_run.md](CLI_IMPROVE_lab_run.md) |
| `record` | Sets the owner's verdict, yes or no, and priority together on one lab proposal, kept apart from the judge's suggestion. Use when the owner decides a proposal after reading the lab's advisory judgment. | [CLI_IMPROVE_lab_record.md](CLI_IMPROVE_lab_record.md) |
