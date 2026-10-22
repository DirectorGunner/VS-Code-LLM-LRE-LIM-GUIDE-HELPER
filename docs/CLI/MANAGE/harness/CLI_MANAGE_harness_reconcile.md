# kaizen.py manage harness reconcile

[Area index and available verbs](CLI_MANAGE_harness.md).

Probes every known control surface able to own a conversation loop, such as Kaizen, Claude Code and Codex, and records its measured facts; it is the harness registry's only writer. Use after installing or updating a harness.

Usage: `kaizen.py manage harness reconcile [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |

Example: `kaizen.py manage harness reconcile --output_json`
