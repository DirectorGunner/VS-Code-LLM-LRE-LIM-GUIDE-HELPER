# kaizen.py manage runtime stop

[Area index and available verbs](CLI_MANAGE_runtime.md).

Stops the managed local ComfyUI runtime and reports it stopped only once its process is gone. Use when generation work is finished and the runtime's memory should be freed.

Usage: `kaizen.py manage runtime stop [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `endpoint` | optional field | loopback ComfyUI endpoint; KAIZEN_COMFYUI_URL then http://127.0.0.1:8188 when omitted |
| `timeout` | optional field | seconds to wait for the runtime to answer; 120 when omitted |

Example: `kaizen.py manage runtime stop --input_json request.json --output_json`
