# kaizen.py manage model register

[Area index and available verbs](CLI_MANAGE_model.md).

Relinks a local model in the workspace catalog, or, given endpoint fields, registers a remote OpenAI-compatible endpoint with the lanes it serves and a failover priority. Use when adding a model source.

Usage: `kaizen.py manage model register [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `action` | optional field | relink\|check\|delete; relink when omitted. Accepted values: check \| relink \| delete. |
| `target_id` | optional field | ollama\|llama_cpp\|transformers: the local model target |
| `model_id` | optional field | the model to act on under the target |
| `path` | optional field | the model path under the models root |
| `workspace_root` | optional field | the workspace whose catalog is written |
| `base_url` | optional field | remote endpoint: its OpenAI-compatible base url, https, or http on loopback or the tailnet. Naming any endpoint field registers an endpoint instead of relinking a local model |
| `lanes` | optional field | remote endpoint: the lanes it serves, a nonempty list drawn from embed, text, judge, and rerank. Accepted values: embed \| text \| judge \| rerank. |
| `model` | optional field | remote endpoint: the model it serves |
| `priority` | optional field | remote endpoint: its failover order, a nonnegative integer, lower first; 100 when omitted |
| `node_id` | optional field | remote endpoint: the fleet node that advertises it |
| `summary` | optional field | remote endpoint: why it is registered; a line naming its url and lanes when omitted |

Example: `kaizen.py manage model register --input_json request.json --output_json`
