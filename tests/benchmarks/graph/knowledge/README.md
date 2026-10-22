# Source-semantic baseline

`tests/knowledge_graph/test_benchmark.py` checks source navigation and callers through the public graph service. One shared source folder and graph store supplies Python classes/functions, Markdown headings and ambiguous labels. Expected selections and callers come from independent source readers, with fixed source assertions and deliberately wrong expectations as negative controls. Run the named module through `tests/run_tests.py`.

```powershell
$env:PYTHONIOENCODING = "utf-8"
& "$env:DEVROOT/Python/venvs/kaizen/Scripts/python.exe" tests/run_tests.py --verbose tests.knowledge_graph.test_benchmark
```

`sources.py` independently parses Python definitions and Markdown headings and identifies direct/imported callers of module-level Python functions. It shares the application's file-selection policy, excludes filesystem links, and does not use graph extraction or graph answers. `validate.py` derives selection and caller expectations from that source evidence. `evaluate.py` compares actual search/return answers from an explicit owned store; it retains denials, limits, omissions and freshness and refuses a store built for another folder.

The baseline covers exact identifiers, unique labels, suffix and substring selection, ambiguous/missing selection, classes and nested functions, headings outside fences, calls through direct names and import aliases, shadowing, non-call references, and failed comparisons. It uses no live control database, Git repository, model or network server. Test-runner cleanup owns its temporary folder/store.

This is bounded regression evidence, not a claim of complete graph precision. Selection expectation readers enumerate Python, Markdown and paths; matching symbols in other code languages are refused when they cannot be independently enumerated. Caller expectations cover resolved incoming calls to module-level functions; their unclassified reference count is source evidence, not a graph-measured result. Full method/dynamic-call behavior uses the separate resolver tests and executed caller-pair oracle. Temporal, project, storage, publication and UI behavior remain covered by their dedicated test modules.
