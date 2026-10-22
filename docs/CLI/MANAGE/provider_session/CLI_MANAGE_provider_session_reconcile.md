# kaizen.py manage provider_session reconcile

[Area index and available verbs](CLI_MANAGE_provider_session.md).

Imports the bytes appended to one registered transcript, or to every registered one, optionally of one provider. Use after a registered session continued, to bring its record up to date.

Usage: `kaizen.py manage provider_session reconcile [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `by_session_id` | optional field | one registered session whose appended tail is imported; exclusive with all |
| `all` | optional field | true to import the appended tail of every registered session; exclusive with by_session_id |
| `provider` | optional field | claude\|codex; limits the sweep to one provider plane |

Example: `kaizen.py manage provider_session reconcile --input_json reconcile.json --output_json`
