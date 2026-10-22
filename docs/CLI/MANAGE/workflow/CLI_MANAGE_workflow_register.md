# kaizen.py manage workflow register

[Area index and available verbs](CLI_MANAGE_workflow.md).

Registers a ComfyUI prompt graph JSON file as a hashed workflow artifact after proving it parses, optionally tied to a task. Use when a new image or media workflow should become runnable.

Usage: `kaizen.py manage workflow register [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `path` | required field | repository path of the ComfyUI prompt JSON, which must be a JSON object |
| `summary` | optional field | what the graph produces; a reference line is recorded when omitted |
| `body` | optional field | longer notes stored with the artifact |
| `task_id` | optional field | the task this graph belongs to |

Example: `kaizen.py manage workflow register --input_json request.json --output_json`
