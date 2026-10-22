# kaizen.py manage database reconcile

[Area index and available verbs](CLI_MANAGE_database.md).

Initializes the control database and its managed folders, or brings an existing database to the current declarations. Use on first install, after an upgrade, or when a command is refused on schema status.

Usage: `kaizen.py manage database reconcile [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `repair_empty_planning` | optional field | true explicitly removes surplus required columns that block inserts in empty planning tables; refuses if related planning records exist; default false |

Example: `kaizen.py manage database reconcile --input_json request.json --output_json`
