# kaizen.py manage intake return

Read the [area workflow and shared prerequisites](CLI_MANAGE_intake.md) before using this command.

Returns one registered content store. Under development: every invocation answers DENIED_UNDER_DEVELOPMENT.

Usage: `kaizen.py manage intake return [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |

Example: `kaizen.py manage intake return --output_json`
