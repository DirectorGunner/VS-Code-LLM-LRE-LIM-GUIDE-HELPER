# kaizen.py manage graph rebuild

[Area index and available verbs](CLI_MANAGE_graph.md).

Builds the source graph of a project folder from its current files, and its Git history when available: packages, files, classes, functions and document sections, with containment and evidenced calls, verifying the new store before it replaces the old one. Use when a graph is missing, refused as mismatched, or must be built again from scratch.

It reads source without running or installing it, takes the newest knowledge_graph.history_commits commits when Git history is available, and writes the store in the Kaizen folder of the project kaizen.py runs in ($KAIZEN for Kaizen itself, else $DEVROOT/PROJECTS/Kaizen_<project folder name>), at db/graph/knowledge.db for that project's own folder and at db/graph/<checkout id>/knowledge.db for any other, with its registration and the page under graph/knowledge/<checkout id> in the same folder.

Current files follow knowledge_graph.source_policy, including local .gitignore files and explicit exclusions. Git is optional. When unavailable, the current folder still builds; previously stored commit frames are retained and labelled unverified against current Git. The report gives the history-unavailable reason and each revision's language and TypeScript configuration coverage.

Available commits follow ancestry order, never committer time: a merge follows its parents and HEAD is the newest commit. The current-folder frame follows retained history.

The new store and page are verified before the first live change, and each live step is checked; a failed step restores the earlier store, page and registration from recovery copies and verifies them, or reports inconsistency and names the copies that could not be restored. Publication is not crash-safe and does not guard concurrent readers.

Usage: `kaizen.py manage graph rebuild [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--repository` | flag | folder whose graph to build or read, kept in the Kaizen folder of the project kaizen.py runs in; Git is optional; a relative path taken from the tool root; defaults to that project's folder; a linked worktree is its own checkout |

Example: `kaizen.py manage graph rebuild --output_json`
