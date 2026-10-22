# kaizen.py manage model reconcile

[Area index and available verbs](CLI_MANAGE_model.md).

Checks the workspace's local model catalog, or with action relink or delete changes one local model's entry. Use when local model files moved or a model call cannot find its weights.

Usage: `kaizen.py manage model reconcile [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `action` | optional field | check\|relink\|delete; check when omitted. Accepted values: check \| relink \| delete. |
| `target_id` | optional field | ollama\|llama_cpp\|transformers: the local model target |
| `model_id` | optional field | the model to act on under the target |
| `path` | optional field | the model path under the models root |
| `workspace_root` | optional field | the workspace whose catalog is written |

Example: `kaizen.py manage model reconcile --input_json request.json --output_json`
