# kaizen.py manage workflow reconcile

[Area index and available verbs](CLI_MANAGE_workflow.md).

Probes the ComfyUI endpoint and validates every registered workflow graph against its live node inventory, reporting each graph the server refuses. Use after updating ComfyUI or its custom nodes.

Usage: `kaizen.py manage workflow reconcile [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `endpoint` | optional field | loopback ComfyUI endpoint; KAIZEN_COMFYUI_URL then http://127.0.0.1:8188 when omitted |
| `probe_timeout` | optional field | seconds to wait for the endpoint probe |

Example: `kaizen.py manage workflow reconcile --input_json request.json --output_json`
