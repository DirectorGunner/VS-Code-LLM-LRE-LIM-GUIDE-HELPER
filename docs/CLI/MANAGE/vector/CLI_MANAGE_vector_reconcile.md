# kaizen.py manage vector reconcile

[Area index and available verbs](CLI_MANAGE_vector.md).

Converges the vector shard onto the control inventory: drops payloads and status rows of files that left it, adds missing status rows, and clears a stale build interrupt marker. Use when `manage vector search` reports drift between the shard and the inventory.

Usage: `kaizen.py manage vector reconcile [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |

Example: `kaizen.py manage vector reconcile --output_json`
