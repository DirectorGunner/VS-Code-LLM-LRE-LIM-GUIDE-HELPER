# kaizen.py verify configuration check

[Area index and available verbs](CLI_VERIFY_configuration.md).

Reports whether the newest recorded configuration generation still matches the bytes of configuration.toml, and which keys were added or removed since it was recorded; writes nothing. Use after editing configuration.toml, or when a setting seems not to take effect, to learn whether `manage configuration sync` must run.

Usage: `kaizen.py verify configuration check [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |

Example: `kaizen.py verify configuration check --output_json`
