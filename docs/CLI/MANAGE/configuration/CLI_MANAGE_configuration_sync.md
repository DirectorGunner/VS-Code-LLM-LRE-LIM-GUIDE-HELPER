# kaizen.py manage configuration sync

[Area index and available verbs](CLI_MANAGE_configuration.md).

Records what configuration.toml holds now as one new generation; the file stays the only authority. Use after editing configuration.toml, when `verify configuration check` reports the file differs from the newest generation.

Usage: `kaizen.py manage configuration sync [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |

Example: `kaizen.py manage configuration sync --output_json`
