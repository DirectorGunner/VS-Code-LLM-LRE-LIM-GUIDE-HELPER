# kaizen.py manage graph return

[Area index and available verbs](CLI_MANAGE_graph.md).

Reads one source graph node by id at the newest or a given revision: its text, calls with their evidence, unresolved call sites, and freshness against the source tree. Use when inspecting a function, class or file that `manage graph search` found.

The answer also gives the snapshot read with its language coverage and extraction gaps. A checkout without a graph is refused, naming `manage graph select` as the required action, and a store whose build facts do not match its registration is refused, naming each failed check and `manage graph rebuild`. A relationship-contract mismatch requires `manage graph reconcile` before reading.

Usage: `kaizen.py manage graph return [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--repository` | flag | folder whose graph to build or read, kept in the Kaizen folder of the project kaizen.py runs in; Git is optional; a relative path taken from the tool root; defaults to that project's folder; a linked worktree is its own checkout |
| `--id` | flag | exact source graph node ID to read |
| `--revision` | flag | number of the stored revision to read at, from 1 to the count the snapshot reports; the newest when omitted |

Example: `kaizen.py manage graph return --id kaizen_components/manage/schema_doc.py::write --revision 1 --output_json`
