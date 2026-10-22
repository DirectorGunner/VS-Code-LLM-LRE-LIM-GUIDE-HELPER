# kaizen.py manage intake search

Read the [area workflow and shared prerequisites](CLI_MANAGE_intake.md) before using this command.

Finds registered content stores. Under development: every invocation answers DENIED_UNDER_DEVELOPMENT.

Usage: `kaizen.py manage intake search [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |

Example: `kaizen.py manage intake search --output_json`
