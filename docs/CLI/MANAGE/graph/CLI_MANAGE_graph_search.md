# kaizen.py manage graph search

[Area index and available verbs](CLI_MANAGE_graph.md).

Walks the source graph from a seed node, following calls both ways in neighbourhood mode or incoming calls in impact mode, and lists the nodes and edges with every limit and omission. Use when exploring how code connects or what a change could affect.

The walk starts at the newest revision or at --revision. --query resolves by the seed rule and --id names an exact source graph node ID.

Neighbourhood mode follows calls to the configured depth and skips hubs only when knowledge_graph.skip_hubs is on, naming each skip; impact mode follows incoming calls, never skips, and marks each path resolved or candidate: possible effects, not a completeness guarantee.

The answer lists one row per node and per edge, every limit and omission, the snapshot read with its language coverage and extraction gaps, and its freshness against the checkout's source tree.

A checkout without a graph is refused, naming `manage graph select` as the required action, and a store whose build facts do not match its registration is refused, naming each failed check and `manage graph rebuild`. A relationship-contract mismatch requires `manage graph reconcile` before reading.

Usage: `kaizen.py manage graph search [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--repository` | flag | folder whose graph to build or read, kept in the Kaizen folder of the project kaizen.py runs in; Git is optional; a relative path taken from the tool root; defaults to that project's folder; a linked worktree is its own checkout |
| `--query` | flag | text the seed rule resolves in order: an exact node id, a unique label, a unique path suffix, a unique substring, then its words matched in labels, names and docstrings and ranked by relevance, the last four among the nodes alive at the revision read; several matches list the candidates and walk nothing |
| `--id` | flag | exact source graph node ID to walk from; the text seed rule is not applied |
| `--mode` | flag | neighbourhood (default) follows calls both ways to the configured depth; impact follows incoming calls, never skips hubs, and marks each path resolved or candidate. Accepted values: neighbourhood \| impact. |
| `--limit` | flag | most nodes listed; knowledge_graph.rows when omitted, never above knowledge_graph.rows_limit |
| `--revision` | flag | number of the stored revision to read at, from 1 to the count the snapshot reports; the newest when omitted |

Example: `kaizen.py manage graph search --query "schema_doc.py" --mode impact --output_json`
