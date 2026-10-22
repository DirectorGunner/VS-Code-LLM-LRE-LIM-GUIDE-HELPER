# kaizen.py manage model search

[Area index and available verbs](CLI_MANAGE_model.md).

Lists the registered model endpoints, or those matching text. Use when finding an endpoint id or reviewing which endpoints serve each lane.

Usage: `kaizen.py manage model search [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--query` | flag | search text; without it, search enumerates every eligible record in deterministic order |
| `--limit` | flag | most rows returned; each leaf's own default when omitted |

Example: `kaizen.py manage model search --query "topic" --output_json`
