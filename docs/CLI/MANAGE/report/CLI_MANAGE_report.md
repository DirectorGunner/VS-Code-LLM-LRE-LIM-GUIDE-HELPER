# kaizen.py manage report

Create and retrieve generated reports over recorded work, by record kind, period or topic.

Open a verb page for its complete command reference.

| Verb | Purpose | Open |
| --- | --- | --- |
| `search` | Finds saved reports by kind or text, newest first, with each report's id, path, summary and hash, without generating one. Use before creating a report, to find an existing one. | [CLI_MANAGE_report_search.md](CLI_MANAGE_report_search.md) |
| `return` | Returns one saved report's id, kind, scope, path, summary and hash; its content is in the file at that path. Use when a report is cited by id. | [CLI_MANAGE_report_return.md](CLI_MANAGE_report_return.md) |
| `create` | Generates a report from recorded work, an inventory of tasks, the ledger, lessons, evidence, lab cases, sources or anti-patterns, a weekly, monthly or yearly period, or a topic, and saves its path and hash. Use when the owner asks for a summary of recorded work. | [CLI_MANAGE_report_create.md](CLI_MANAGE_report_create.md) |
