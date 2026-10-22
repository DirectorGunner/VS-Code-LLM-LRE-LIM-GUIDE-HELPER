# kaizen.py manage graph

The source graph of a local project folder: packages, files, classes, functions and document sections, with parent containment and evidenced calls. Git is optional and adds retained commit history. A plain folder or a repository without commits can build a current-file graph.

Current files are selected by knowledge_graph.source_policy: local .gitignore files and explicit excluded_names/excluded_paths. Git is never invoked to select files. Ignore rules apply to tracked and untracked files alike; global Git exclusions and the index do not override them. Link entries are identified but never followed.

Every verb acts on --repository, else the folder of the project kaizen.py runs in. Every graph is kept in that project's Kaizen folder ($KAIZEN for Kaizen itself, else $DEVROOT/PROJECTS/Kaizen_<project folder name>): its store at db/graph/knowledge.db for the project's own folder and at db/graph/<checkout id>/knowledge.db for any other, its page under graph/knowledge/<checkout id>, and its registration. select, rebuild and reconcile also remove the store, page and staging folders of any checkout that Kaizen folder holds without a registration, holding that checkout's build lock, and answer them under orphans.

select loads or builds and reports source freshness; rebuild derives current files and available history; reconcile refreshes current files and reconciles available commits. When Git is unavailable, stored history is retained and labelled unverified. search walks from a seed and return reads a node with its evidence. Stores requiring a relationship-contract update must be reconciled before reading or restoring their page.

Open a verb page for its complete command reference.

| Verb | Purpose | Open |
| --- | --- | --- |
| `search` | Walks the source graph from a seed node, following calls both ways in neighbourhood mode or incoming calls in impact mode, and lists the nodes and edges with every limit and omission. Use when exploring how code connects or what a change could affect. | [CLI_MANAGE_graph_search.md](CLI_MANAGE_graph_search.md) |
| `return` | Reads one source graph node by id at the newest or a given revision: its text, calls with their evidence, unresolved call sites, and freshness against the source tree. Use when inspecting a function, class or file that `manage graph search` found. | [CLI_MANAGE_graph_return.md](CLI_MANAGE_graph_return.md) |
| `select` | Opens the selected checkout's source graph, loading its registered store or building it, and reports its identity, coverage, freshness and the reconcile command that refreshes it. Use before `manage graph search` or `manage graph return` in a project, to load its graph. | [CLI_MANAGE_graph_select.md](CLI_MANAGE_graph_select.md) |
| `rebuild` | Builds the source graph of a project folder from its current files, and its Git history when available: packages, files, classes, functions and document sections, with containment and evidenced calls, verifying the new store before it replaces the old one. Use when a graph is missing, refused as mismatched, or must be built again from scratch. | [CLI_MANAGE_graph_rebuild.md](CLI_MANAGE_graph_rebuild.md) |
| `reconcile` | Refreshes a project folder's stored source graph: re-extracts the current files and, with Git, adds the commits missing from the configured window. Use after code changes, when `manage graph select` or `manage graph search` reports the graph is stale. | [CLI_MANAGE_graph_reconcile.md](CLI_MANAGE_graph_reconcile.md) |
| `wiki` | Regenerates or checks the codebase wiki: one page per folder that holds code, from the selected checkout's registered source graph, under docs/codebase_wiki/ of the project's data root, routing from a root page down the folder tree. Use after `manage graph reconcile` to give readers a map of the code, or to confirm the pages are current. | [CLI_MANAGE_graph_wiki.md](CLI_MANAGE_graph_wiki.md) |
