# kaizen.py manage intake admit

Read the [area workflow and shared prerequisites](CLI_MANAGE_intake.md) before using this command.

Admits an exact source package into a digest store after an acceptable source-conformance receipt, persisting structured units and admission lineage while preserving original asset paths. Under development: every invocation answers DENIED_UNDER_DEVELOPMENT.

Usage: `kaizen.py manage intake admit [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |

Example: `kaizen.py manage intake admit --output_json`
