# kaizen.py verify audit

`lint` checks code files against the declared bounds, `contract_lint` checks prose for filler, hedging, and repetition, and `pii_scan` scans text for secrets and personal data and records the scan. Each answers with its findings and counts by severity. Past `cli.audit_report_finding_threshold` findings, or on `--report`, the answer goes to a report file under work/ and the counts and path come back. `return` reads a recorded `lint` run by run id.

Open a verb page for its complete command reference.

| Verb | Purpose | Open |
| --- | --- | --- |
| `search` | Lists the audit checks and names the active and the last completed recorded lint runs, whose ids `verify audit return` reads. Use when looking for the newest whole-codebase lint run to read its findings. | [CLI_VERIFY_audit_search.md](CLI_VERIFY_audit_search.md) |
| `return` | Returns the findings of one recorded lint run by its run id. Use when `verify audit search` or a report names a lint run and its findings are needed. | [CLI_VERIFY_audit_return.md](CLI_VERIFY_audit_return.md) |
| `lint` | Checks code files against the declared bounds on file length, line length, comments, naming and paths, with --tokens the whole-file token bound, and type-checks Python files with Pyrefly. Given a path, or paths for several in one call, it answers their findings and records each checked file's lint record, its hash, time and finding count, which a run task naming that file completes on; without either it checks the whole codebase and records the run and every finding. Use after writing or refactoring code, and before completing a task that changed code files. | [CLI_VERIFY_audit_lint.md](CLI_VERIFY_audit_lint.md) |
| `contract_lint` | Checks prose, given as text or as a file, for filler, hedging and repeated sentences, and answers with the hits and their counts, or writes them to a report under work/ when there are many or --report asks. Use before recording rule, contract or design prose, to remove wording that adds nothing. | [CLI_VERIFY_audit_contract_lint.md](CLI_VERIFY_audit_contract_lint.md) |
| `pii_scan` | Scans text, given inline or as a file, for secrets and personal data, records the scan, and answers with its hits. Use before text that may hold credentials, keys or personal details is stored in a record, a report or a delegation packet. | [CLI_VERIFY_audit_pii_scan.md](CLI_VERIFY_audit_pii_scan.md) |
