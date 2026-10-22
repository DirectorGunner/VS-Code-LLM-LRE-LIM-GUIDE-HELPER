# kaizen.py scope answer unanswered

[Area index and available verbs](CLI_SCOPE_answer.md).

Lists every open question across all goals, programs, plans and research records, newest asked first, a page at a time in a terminal, or saves the newest or oldest of them as a Markdown report under generation/reports. Use when looking for decisions still owed before work can proceed.

Show open questions, newest originally asked first, with each question ID, parent ID, original creation time and complete text. Tied timestamps use question ID for stable ordering. The list is one snapshot; answering a question later still validates its current state.

When both input and output are terminals, show ten questions per page automatically. Enter or N advances; X, Ctrl+C or end of input exits successfully. --output_json, --outputfile and redirected input or output never prompt.

Use `--outputfile <count> current` for the newest open questions, or `--outputfile <count> oldest` for the oldest. The count must be a positive decimal integer. The report contains at most that many questions, including a valid empty report when none remain.

Reports are saved under KAIZEN/generation/reports as yyyyMMddHHmmss_1_unanswered_questions_current.md or yyyyMMddHHmmss_1_unanswered_questions_oldest.md, using UTC. If that name exists, the sequence advances to 2, 3 and onward while preserving every existing file. Each report names its observation time and source data root. The response supplies the path, actual count and SHA-256.

Usage: `kaizen.py scope answer unanswered [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--outputfile` | flag | takes two values: a positive decimal count and current\|oldest; save at most that many open questions as a Markdown file in KAIZEN/generation/reports without prompting |

Example: `kaizen.py scope answer unanswered`
