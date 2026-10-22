# kaizen.py manage gui explorer

[Area index and available verbs](CLI_MANAGE_gui.md).

Opens the database explorer window on the control database, read-only, with its catalog, rows, records and schema. Use when the owner asks to browse records in a window.

Usage: `kaizen.py manage gui explorer [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--database` | flag | select the database explorer window: the control database read-only, with its catalog, rows, records, and schema, and any other SQLite or Turso file opened from inside it |

Example: `kaizen.py manage gui explorer --database`
