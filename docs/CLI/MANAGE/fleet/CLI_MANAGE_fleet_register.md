# kaizen.py manage fleet register

[Area index and available verbs](CLI_MANAGE_fleet.md).

Registers this machine as a fleet node with its role, display name and capabilities. Use when a machine joins the fleet as a coordinator, worker, hub or model-server.

Usage: `kaizen.py manage fleet register [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `role` | required field | coordinator, worker, hub, or model-server: what this node is in the fleet. Accepted values: coordinator \| worker \| hub \| model-server. |
| `tailnet_name` | optional field | display name for this node; the machine's own display name when omitted |
| `capabilities` | optional field | a JSON object describing what this node can run |
| `summary` | optional field | why the node is being registered; a reference line is recorded when omitted |

Example: `kaizen.py manage fleet register --input_json request.json --output_json`
