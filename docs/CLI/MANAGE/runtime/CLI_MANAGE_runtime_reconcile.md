# kaizen.py manage runtime reconcile

[Area index and available verbs](CLI_MANAGE_runtime.md).

Reports the managed local ComfyUI runtime's installation, process and whether its loopback endpoint answers, changing nothing. Use before running a ComfyUI workflow, or when a generation call fails.

Usage: `kaizen.py manage runtime reconcile [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `endpoint` | optional field | loopback ComfyUI endpoint; KAIZEN_COMFYUI_URL then http://127.0.0.1:8188 when omitted |
| `timeout` | optional field | seconds to wait for the runtime to answer; 120 when omitted |

Example: `kaizen.py manage runtime reconcile --input_json request.json --output_json`
