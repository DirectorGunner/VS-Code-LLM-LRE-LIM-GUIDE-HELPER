# kaizen.py manage graph select

[Area index and available verbs](CLI_MANAGE_graph.md).

Opens the selected checkout's source graph, loading its registered store or building it, and reports its identity, coverage, freshness and the reconcile command that refreshes it. Use before `manage graph search` or `manage graph return` in a project, to load its graph.

The report also names the project and worktree identity, the page path, and the chooser page listing every registered checkout whose page shares its graph/knowledge folder.

Freshness compares the selected current-file manifest and analyzed source hashes independently of Git. Git availability and history are reported separately, with unknown head/dirty state when unavailable. Nothing is launched. The selected folder is --repository, else the active project the harness serves.

A registered graph loads only when its registration names that folder and its own store path and the store matches the registration by build project, build stamp, head, dirty flag, input sha256 and store sha256; otherwise select is refused, naming each failed check and manage graph rebuild. A stored graph requiring a relationship-contract update is refused with manage graph reconcile as the required action. Source-fingerprint freshness is checked separately.

A page whose registered location differs, that is missing, or that fails its registered sha256, is rendered again from the verified store and published in the same call, with the state page restored. A folder on another drive is shown under the declared root that holds it; suggested commands quote its repository path as one shell word.

Usage: `kaizen.py manage graph select [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--repository` | flag | folder whose graph to build or read, kept in the Kaizen folder of the project kaizen.py runs in; Git is optional; a relative path taken from the tool root; defaults to that project's folder; a linked worktree is its own checkout |

Example: `kaizen.py manage graph select --repository ../other-project --output_json`
