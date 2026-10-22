# kaizen.py manage vector activate

[Area index and available verbs](CLI_MANAGE_vector.md).

Probes and activates one exact reranker model revision for code-vector search, the configured revision when none is named. Use after installing a new reranker revision.

Usage: `kaizen.py manage vector activate [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `reranker_revision` | optional field | the reranker model revision; the configured one when omitted |
| `workspace_root` | optional field | the workspace whose store is activated |
| `dev_root` | optional field | the folder holding the shared Python environment, inside DEVROOT; DEVROOT when omitted, and refused while DEVROOT is undeclared |

Example: `kaizen.py manage vector activate --input_json request.json --output_json`
