# kaizen.py manage database backup

[Area index and available verbs](CLI_MANAGE_database.md).

Creates a recoverable backup of the control database in its backups folder, with a manifest of hashes. Use when the owner asks for a backup.

Usage: `kaizen.py manage database backup [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |

Example: `kaizen.py manage database backup --output_json`
