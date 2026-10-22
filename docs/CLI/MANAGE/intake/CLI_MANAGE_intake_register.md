# kaizen.py manage intake register

Read the [area workflow and shared prerequisites](CLI_MANAGE_intake.md) before using this command.

Registers a content store: YouTube ingest uses youtube-ingest/v1 at db/ingest.db and digest uses youtube-digest/v1 at db/digest.db. Under development: every invocation answers DENIED_UNDER_DEVELOPMENT.

Usage: `kaizen.py manage intake register [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |

Example: `kaizen.py manage intake register --output_json`
