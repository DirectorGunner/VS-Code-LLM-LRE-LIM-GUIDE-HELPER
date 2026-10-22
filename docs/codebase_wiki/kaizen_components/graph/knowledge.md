# `kaizen_components/graph/knowledge`

[Up: `kaizen_components/graph`](../graph.md) · [Codebase wiki](../../CODEBASE_WIKI.md)

The knowledge graph of a selected folder: packages, files, classes, functions and document sections with parent containment, and calls with source evidence over the current snapshot and optional retained Git history. Each selected folder has a derived store, registered page and stable checkout identity.

## Folders

- [`kaizen_components/graph/knowledge/view`](knowledge/view.md)

## Files

- `__init__.py`: The knowledge graph of a selected folder: packages, files, classes, functions and document sections with parent containment, and calls with source evidence over the current snapshot and optional retained Git history.
- `assemble.py`: Union of the extracted revisions into the page payload: every node and edge with the revision intervals it is alive in, text variants where a node's label, docstring, names or kind changed, evidence sites each holding the revisions its rule, status and candidates were found in, unresolved sites with their reasons and each revision's lines, positions from the layout, the per-revision accounting with each revision's language coverage and TypeScript configurations, and the snapshot that identifies the build.
- `build.py`: Rebuild and reconcile of the knowledge graph store and page.
- `chooser.py`: The chooser page: one static HTML list of the registered checkout graphs whose pages lie in one viewer root, each with its identity, snapshot and page link, written beside the per-checkout page directories so a link is the checkout id and the page name.
- `configuration.py`: The ``[knowledge_graph]`` section of configuration.toml, read through the shared settings reader so an undeclared or unusable value refuses by name: the retained commit window, the neighbourhood walk depth with its hard bound, the degree above which a node counts as a hub and whether exploration skips hubs, the result row target with its hard bound, and the filesystem source policy.
- `folder_inputs.py`: Filesystem source enumeration with an explicit policy and no Git process dependency.
- `frames.py`: Stored extraction frames of commit revisions, so a reconcile reads a commit it extracted before instead of extracting it again.
- `history.py`: Optional Git history discovery, independent of current-folder admission and source collection.
- `inputs.py`: Read-only inputs of the knowledge graph builder: the languages, the inclusion rule and the count by extension of the listed files it leaves out, retained commit blobs through Git, and current files through the configured filesystem policy or a stored build's explicit policy.
- `layout.py`: Node placement: a three-dimensional position for every node, top-level folders on a sphere and every child on a sphere around its parent in a direction fixed by a hash of its id, so that proximity in space means containment and placement, never dependency strength; and a flat plane position with a box, every leaf one cell and every container packing its children's boxes into snake rows in link order.
- `orphans.py`: Checkout folders no registration names.
- `page.py`: The whole-graph page: the template with the project's name as its title and the harness's own logo, read from the engine root because renderer assets belong to the harness and never to the analyzed project, the payload as JSON inside a data script element, and the view files concatenated in their run order inside a script element.
- `page_template.html`
- `project.py`: The project context every graph verb shares: the repository a verb acts on, chosen by an explicit --repository, else the active root the harness names, and the stable identities and harness-owned storage of that folder.
- `publish.py`: Publication of one build.
- `python_extract.py`: Python source nodes and calls over one revision: parse lexical scopes, preserve class bases for method resolution, and emit call evidence with unresolved reasons and bounded candidate sets.
- `reads.py`: Reads over the derived store: the seed rule that turns a query into one node or a candidate list among the nodes alive at the revision read, by the label each held there, every node answered with the label and kind it held at that revision, bounded neighbourhood walks with named hub skips, impact walks that never skip and carry the weakest status of the path that reached each node, the return of one node with its evidence at a revision, the snapshot with the extractor, language coverage, skipped subjects and TypeScript configurations of the build and the revision read, the freshness of the store's source tree against the working tree, and the fixed text rendering of every answer.
- `relationship_contract.py`: The persisted source graph contract: source nodes, containment and evidenced calls.
- `resolve.py`: Static resolution of Python call and base-class expressions against the repository: a bare name by lexical scope, a module-level alias through the name it copies and a member import through the re-exports of repository modules, both under a bound depth and a cycle guard, a name no scope binds through the module's star imports, the last first, before it is taken for a builtin, an attribute by the module, class or instance its base names, a dotted chain by the module path it spells, a bare import naming a module beside the importer as a candidate, and a class member by Python's method resolution order: a memoized C3 linearization of the repository classes, in which a base that names no repository class is one opaque marker and object is the terminal every order ends in.
- `resolve_bases.py`: The resolution record and the class-base rules of the resolver.
- `resolve_shared.py`: The members the Resolver parts share, declared once so a type checker can follow them from part to part.
- `retained_history.py`: Retain stored commit frames when optional Git history cannot be refreshed.
- `revision.py`: One revision of the repository as a graph: its nodes, its edges with their evidence sites, and every unresolved site with its reason, extracted from the files of one commit or of the working tree.
- `scopes.py`: Lexical scopes of one Python module: every binding of every name in every scope with its line and what it binds, so that a name at a call site resolves by Python's own rules, the local scope, the enclosing function scopes, the module, then the builtins, where a class body binds names for itself only and never for the functions inside it.
- `scripts_md.py`: Source definitions for JavaScript, PowerShell, shell and uncompiled TypeScript, plus Markdown sections.
- `store.py`: The derived store of the knowledge graph: one SQLite file holding exactly the page payload, one row per node and per edge with their evidence as JSON columns, a full-text index of each node's labels, names and docstrings, one row per revision, one build row carrying the snapshot identity, the extraction frame of each commit with the key of the extractor that made it (frames.py), and the retained ``tests`` table every repository-owned durable database carries.
- `ts_extract.js`
- `typescript.py`: The bridge to the TypeScript compiler, under one policy that keeps harness tooling apart from project inputs.
- `wiki.py`: The codebase wiki: one generated markdown page per folder of a project's knowledge graph whose tree holds code, read at the store's newest revision and routing from a root page down the folder tree.

## Command areas whose handler reaches this folder

- [`kaizen.py manage graph`](../../../CLI/MANAGE/graph/CLI_MANAGE_graph.md)

## Calls into other folders, as caller and callee pairs

- [`kaizen_components`](../../kaizen_components.md): 84
- [`kaizen_components/orchestration`](../orchestration.md): 2

## Calls from other folders, as caller and callee pairs

- [`tests/knowledge_graph`](../../tests/knowledge_graph.md): 223
- [`kaizen_components/manage`](../manage.md): 31
- [`tests/records`](../../tests/records.md): 17
- [`tests/benchmarks/graph/knowledge`](../../tests/benchmarks/graph/knowledge.md): 8
- [`tests`](../../tests.md): 3
