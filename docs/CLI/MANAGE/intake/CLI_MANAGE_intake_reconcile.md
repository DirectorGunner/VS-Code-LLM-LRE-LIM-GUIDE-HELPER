# kaizen.py manage intake reconcile

Read the [area workflow and shared prerequisites](CLI_MANAGE_intake.md) before using this command.

Compares registered package bindings with stored content and current source assets and returns the drift and pending request identities. Under development: every invocation answers DENIED_UNDER_DEVELOPMENT.

Usage: `kaizen.py manage intake reconcile [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |

Example: `kaizen.py manage intake reconcile --output_json`
