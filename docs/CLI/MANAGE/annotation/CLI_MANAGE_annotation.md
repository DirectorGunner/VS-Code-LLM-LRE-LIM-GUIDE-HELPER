# kaizen.py manage annotation

An observation made while managing that is outside the current work: noticed in passing, not part of the record being managed, and recorded for later review.

Open a verb page for its complete command reference.

| Verb | Purpose | Open |
| --- | --- | --- |
| `search` | Finds annotations by text, or lists every one in order. Use before managing a record or a file, to see what was noticed there earlier. | [CLI_MANAGE_annotation_search.md](CLI_MANAGE_annotation_search.md) |
| `return` | Returns one annotation by id with its target, note, owning layer and code lines. Use when a search row, a report or another record names an annotation and its full note is needed. | [CLI_MANAGE_annotation_return.md](CLI_MANAGE_annotation_return.md) |
| `add` | Records an annotation: one observation, made while managing, about a record such as a goal, plan, task or GOTCHA, or about a code file or line range, that lies outside the record being managed, kept for later review. Use when management work turns up something worth remembering that the record in hand does not cover. | [CLI_MANAGE_annotation_add.md](CLI_MANAGE_annotation_add.md) |
| `revise` | Records a corrected note that replaces an earlier annotation on the same record or file, which stays archived. Use when a recorded management observation turns out wrong or incomplete; an observation about a different record or file is a new annotation. | [CLI_MANAGE_annotation_revise.md](CLI_MANAGE_annotation_revise.md) |
| `purge` | Deletes the named annotations, given as a list of ids; it is the only way a note is ever deleted. Use only when the owner asks for those notes to be removed. | [CLI_MANAGE_annotation_purge.md](CLI_MANAGE_annotation_purge.md) |
