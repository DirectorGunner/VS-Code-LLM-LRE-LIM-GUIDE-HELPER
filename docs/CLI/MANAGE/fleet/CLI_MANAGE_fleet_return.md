# kaizen.py manage fleet return

[Area index and available verbs](CLI_MANAGE_fleet.md).

Returns one fleet node from the roster by node id. Use when a node's role, capabilities or last heartbeat is needed.

Usage: `kaizen.py manage fleet return [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--id` | flag | ID of the record to read or change |

Example: `kaizen.py manage fleet return --id <node-id> --output_json`
