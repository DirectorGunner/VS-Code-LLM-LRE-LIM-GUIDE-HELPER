# `tests/knowledge_graph`

[Up: `tests`](../tests.md) · [Codebase wiki](../CODEBASE_WIKI.md)

No package docstring says what this folder is for.

## Files

- `dependency_probe.py`: A child-process probe of the optional dependencies: which node executable the PATH resolves, the compiler status under the harness's engine root, a build of a scratch repository holding the fixture's TypeScript project with the language coverage the report carries, and two reads over the built store, printed as one JSON line. test_dependencies.py runs it under an environment overlay whose PATH holds no node.
- `graph_fixture.py`: Shared support for the knowledge graph tests: a scratch git repository with designed Python, markdown, JavaScript and configuration subjects across two commits and a modified working tree, two commits whose node labels and kinds change, the settings the builds and reads take, one build into scratch store, page and staging paths, an empty in-memory control database for the service tests, the declared roots and the simulated other volume the repository path tests take, and the node and Playwright lookups the browser and view checks need.
- `graph_view.js`
- `init_smoke_harness.js`
- `oracle.py`: Independent resolver evidence from Python's symtable and traced call pairs.
- `page_probe.js`
- `registration_support.py`: Shared pieces of the manage graph tests: the verb namespaces, file digests and folder listings, the patch that selects a scratch project, and the identifier resolution check.
- `test_benchmark.py`: Independent source semantics and actual graph reads over one shared owned folder/store.
- `test_browser.py`: The assembled page initializes in the installed Edge and Chrome under headless Playwright: the page built from the scratch repository, whose extracted text carries `&lt;!--`, `&lt;script` and `&lt;/script>`, reaches its node-count status with no page error and no console error, and the page built from two commits in which a heading was renamed and a function became a class names and draws each of them at each revision as it stood there.
- `test_dependencies.py`: The optional dependencies and TypeScript discovery exercised without uninstalling anything: a node name the PATH does not resolve, a scratch root without the tracked compiler, a build over the fixture's TypeScript project with the bridge absent, a child process whose PATH holds no node, and a root-level project with a nested package outside the extension layout built through the harness's compiler and through the line patterns, and rebuild and search through kaizen.py started in a scratch project's code folder, under a scratch tool root, with a PATH without node.
- `test_evidence.py`: Call evidence at each revision: preserve resolution status, candidates, sites and unresolved line movement through assembly and storage.
- `test_folders.py`: Folder graphs without Git, optional history failures, preserved stored frames and versioned source freshness.
- `test_frames.py`: Commit frames: a frame decodes to the values and types of the revision it holds, a reconcile reads each stored commit whose frame the current extractor made and extracts every other one, and the payload is the one a full extraction gives.
- `test_graph_view.js`
- `test_init_smoke.js`
- `test_init_smoke_panels.js`
- `test_inputs.py`: Git runs inert and within time limits.
- `test_page.py`: Page assembly: the payload's `&lt;` is embedded as \u003c so `&lt;!--`, `&lt;script` and `&lt;/script>` in extracted text survive the round trip through the page's data script, the view script closes no script element early, the four markers are filled once each, the title names the project, and a stray view file is a defect.
- `test_project.py`: The project context of the graph verbs over scratch repositories: an explicit selection wins over the active root and every selection is labelled by how it was chosen, the selected project's code folder as the active project.
- `test_publication.py`: Publication of a build over scratch repositories.
- `test_reads.py`: Reads over a store built from the scratch repository: the seed rule order, neighbourhood walks with their depth cut and named hub skips, impact walks that never skip and mark each path, row limits with their omissions, return at the newest and at an earlier revision, unresolved rows, the extraction facts and coverage every answer's snapshot and text header carry, and freshness in its three states with its scope.
- `test_registration.py`: The manage graph verbs over an in-memory control database and scratch checkouts, with the selected project's code folder and Kaizen folder scratch folders too, so no graph reaches a real data root: an unregistered checkout denies by name and points at select, select builds a missing graph and then loads it, every answer names the project, search and return read the selected checkout's own store with --repository, two checkouts keep separate stores, pages and registrations under one chooser, a publication failure names its files tool-root-relative, the selected project's own folder keeps its store at db/graph/knowledge.db in the selected Kaizen folder and another folder's checkout at db/graph/&lt;checkout id>/knowledge.db there, with no Kaizen folder made for that folder, a chooser failure after publication is reported in the OK answer, the harness entry passes its source root, and every flag denial is typed.
- `test_resolver.py`: The resolver fixtures against the independent oracle: every case of fixtures/cases.json is extracted as an in-memory revision and compared with its expectations, including the unresolved bases and truncation a call site names, and the oracle, Python's own symtable and a traced execution of each case's entry that records every call from the case's code into its functions by caller, call-site line, callee spelling and callee, runs again in a child process and must agree with the shipped fixtures/oracle_results.json.
- `test_source_policy.py`: Configured filesystem selection, typed policy refusals and saved-policy freshness without Git enumeration.
- `test_store.py`: Store builds over a scratch repository: a rebuild writes the store, the page and the registration and leaves only the lock anchor in staging, a reconcile keeps the commits beyond a narrowed window and reports the limit while carrying the retained test rows over, a failed or blocked build leaves the last store and page untouched, and the store and the page keep each revision's label and kind of a node whose label or kind changed between two commits.
- `test_view.py`: The ported node checks of the view over the derived store's payload: the pure-function checks and the offscreen smoke test load the component's view files in the page's declared order through an ordered file list passed as a JSON file.
- `test_viewer_folders.py`: Plain folders under a scratch DEVROOT selected through manage graph select: every page lands under graph/knowledge in the selected Kaizen folder, whose one chooser lists each graph, the folders themselves gain nothing, and two folders of the same name keep separate graphs there.
- `test_wiki.py`: The codebase wiki: pages for exactly the folders whose tree holds code, routed from the root page, each with its purpose, files and first sentences, reaching command areas and calls by folder; check and regenerate against the files; and a build that leaves the wiki folder out of every revision.

## Calls into other folders, as caller and callee pairs

- [`kaizen_components/graph/knowledge`](../kaizen_components/graph/knowledge.md): 223
- [`kaizen_components/database_lifecycle`](../kaizen_components/database_lifecycle.md): 21
- [`kaizen_components`](../kaizen_components.md): 16
- [`tests/benchmarks/graph/knowledge`](benchmarks/graph/knowledge.md): 14
- [`kaizen_components/manage`](../kaizen_components/manage.md): 12
- [`tests`](../tests.md): 2
- [`kaizen_components/orchestration`](../kaizen_components/orchestration.md): 1
