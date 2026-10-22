# kaizen.py manage bootstrap check

[Area index and available verbs](CLI_MANAGE_bootstrap.md).

Checks published source documents, docs/BOOTSTRAP.md and managed outputs against their recorded generations; excludes the local AGENTS.md and CLAUDE.md files and writes nothing. Use after source or template changes to inspect drift and pending publication recovery.

Usage: `kaizen.py manage bootstrap check [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |

Example: `kaizen.py manage bootstrap check --output_json`
