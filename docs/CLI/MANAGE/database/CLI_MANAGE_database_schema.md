# kaizen.py manage database schema

[Area index and available verbs](CLI_MANAGE_database.md).

Regenerates or checks docs/DB_SCHEMA_KAIZEN.md against the schema declarations without changing the live database; with --projects, run from Kaizen, also brings every registered project's control database to the current schema and writes its schema pages. Use after a schema declaration changes.

Select one action: --regenerate or --check. No action displays this help. The two actions cannot be combined.

Usage: `kaizen.py manage database schema [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--regenerate` | flag | regenerate the reference file from its declarations |
| `--check` | flag | check whether the reference file matches its declarations; write nothing |
| `--projects` | flag | run in KAIZEN only: also bring every registered project's control database to the current schema in place and write its two schema pages, or with --check report each project's drift and write nothing |

Example: `kaizen.py manage database schema --check --output_json`
