# kaizen.py verify database check

[Area index and available verbs](CLI_VERIFY_database.md).

Reports the control database's schema status and its difference from the declared schema, and with integrity true adds an integrity scan. Use when a command is refused on schema status or drift, after a reconcile, or when the database may be damaged.

Usage: `kaizen.py verify database check [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `integrity` | optional field | true to add the integrity scan to the schema status |

Example: `kaizen.py verify database check --input_json request.json --output_json`
