# kaizen.py manage configuration prune

[Area index and available verbs](CLI_MANAGE_configuration.md).

Deletes every recorded configuration generation but the newest, with its settings. Use when the recorded history of configuration.toml is no longer needed.

Usage: `kaizen.py manage configuration prune [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |

Example: `kaizen.py manage configuration prune --output_json`
