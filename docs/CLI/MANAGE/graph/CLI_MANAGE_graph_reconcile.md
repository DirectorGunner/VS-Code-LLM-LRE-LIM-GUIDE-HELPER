# kaizen.py manage graph reconcile

[Area index and available verbs](CLI_MANAGE_graph.md).

Refreshes a project folder's stored source graph: re-extracts the current files and, with Git, adds the commits missing from the configured window. Use after code changes, when `manage graph select` or `manage graph search` reports the graph is stale.

Current files are always extracted again under the configured source policy. When Git is available, stored commits still present are retained, missing commits from the configured window are added, and that combined history is ordered by ancestry: a commit whose stored frame the same extractor made is read from the store, and every other commit is extracted. When Git or a retained commit object is unavailable, stored commit frames are preserved and their history is labelled unverified. Reconciliation also applies the source/call relationship contract to retained frames, and the report gives the retained range and limits.

Usage: `kaizen.py manage graph reconcile [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--repository` | flag | folder whose graph to build or read, kept in the Kaizen folder of the project kaizen.py runs in; Git is optional; a relative path taken from the tool root; defaults to that project's folder; a linked worktree is its own checkout |

Example: `kaizen.py manage graph reconcile --output_json`
