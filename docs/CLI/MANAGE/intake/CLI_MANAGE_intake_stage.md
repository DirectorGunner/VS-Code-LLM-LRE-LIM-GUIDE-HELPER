# kaizen.py manage intake stage

Read the [area workflow and shared prerequisites](CLI_MANAGE_intake.md) before using this command.

Imports exact caption units and optional frame references from one YouTube video folder into structured storage and returns the package identity and hashes for later selection and verification. Under development: every invocation answers DENIED_UNDER_DEVELOPMENT.

Usage: `kaizen.py manage intake stage [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |

Example: `kaizen.py manage intake stage --output_json`
