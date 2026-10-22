# kaizen.py manage runtime start

[Area index and available verbs](CLI_MANAGE_runtime.md).

Starts the managed local ComfyUI runtime as one detached loopback process, records its process id and log, and waits up to the timeout for it to answer; a runtime already running is refused. Use before running a ComfyUI workflow when the runtime is not up.

Usage: `kaizen.py manage runtime start [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `endpoint` | optional field | loopback ComfyUI endpoint; KAIZEN_COMFYUI_URL then http://127.0.0.1:8188 when omitted |
| `timeout` | optional field | seconds to wait for the runtime to answer; 120 when omitted |

Example: `kaizen.py manage runtime start --input_json request.json --output_json`
