# kaizen.py adapt situation

The current state of the ADAPT cycle around one goal, program, plan, or research record, computed from record states in one read and stored nowhere. `report` walks the hierarchy from the id given: the record's state, its items counted by state, the last completed item by order, the next open item, the state move the record can take, the path above it, and the open blockers and active lessons on the tasks under it; a record on a work item nests that item's report. `search` lists the records the report accepts, most recently touched first, for a caller that no longer holds the id. The report carries no decision or authorization: those stay in the record bodies and the work root.

Open a verb page for its complete command reference.

| Verb | Purpose | Open |
| --- | --- | --- |
| `search` | Lists the records the situation report accepts, most recently touched first. Use when the id of the record to report on is no longer known. | [CLI_ADAPT_situation_search.md](CLI_ADAPT_situation_search.md) |
| `report` | Reports the current ADAPT state around one goal, program, plan or research record, computed in one read and stored nowhere: its state, its items by state, the last completed and next open item, the state move it can take, the path above it, and the open blockers and active lessons on the tasks under it. Use when resuming work or checking progress on a record. | [CLI_ADAPT_situation_report.md](CLI_ADAPT_situation_report.md) |
