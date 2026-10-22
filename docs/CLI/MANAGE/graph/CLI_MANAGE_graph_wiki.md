# kaizen.py manage graph wiki

[Area index and available verbs](CLI_MANAGE_graph.md).

Regenerates or checks the codebase wiki: one page per folder that holds code, from the selected checkout's registered source graph, under docs/codebase_wiki/ of the project's data root, routing from a root page down the folder tree. Use after `manage graph reconcile` to give readers a map of the code, or to confirm the pages are current.

Each page states what its folder is for from the package docstring, links each subfolder's page with the first sentence of its docstring, lists the folder's files with the first sentence of each docstring, names the command areas whose handler reaches the folder through resolved calls, and counts the calls it makes into other folders and receives from them, all from the graph's newest revision. Only folders whose tree holds code get a page, and the root page CODEBASE_WIKI.md leads to the top folders. A build leaves the wiki folder out of the graph, so the graph never reads it back.

A graph that is missing or does not match its registration is refused as manage graph search refuses it; the answer gives the graph's freshness beside the pages, so run manage graph reconcile first when it is stale. Check names the drifted, missing and stray pages.

Select one action: --regenerate or --check. No action displays this help. The two actions cannot be combined.

Usage: `kaizen.py manage graph wiki [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--regenerate` | flag | write every page under docs/codebase_wiki/ of the project's data root and remove every other file there |
| `--check` | flag | compare the pages under docs/codebase_wiki/ with the registered graph's rendering; write nothing |

Example: `kaizen.py manage graph wiki --check --output_json`
