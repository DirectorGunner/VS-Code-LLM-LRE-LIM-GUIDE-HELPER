# kaizen.py manage database

Manage the control-database lifecycle and its generated schema documentation.

Open a verb page for its complete command reference.

| Verb | Purpose | Open |
| --- | --- | --- |
| `reconcile` | Initializes the control database and its managed folders, or brings an existing database to the current declarations. Use on first install, after an upgrade, or when a command is refused on schema status. | [CLI_MANAGE_database_reconcile.md](CLI_MANAGE_database_reconcile.md) |
| `purge` | Plans the removal of named root records, or applies exactly that saved plan once its plan_sha256 is confirmed. Use when the owner asks for specific records to be deleted from the control database. | [CLI_MANAGE_database_purge.md](CLI_MANAGE_database_purge.md) |
| `backup` | Creates a recoverable backup of the control database in its backups folder, with a manifest of hashes. Use when the owner asks for a backup. | [CLI_MANAGE_database_backup.md](CLI_MANAGE_database_backup.md) |
| `restore` | Plans a restore of the control database from a backup folder, which is the default, or applies exactly that plan once its hash is confirmed, taking a rescue snapshot of the current database first. Use when the database must return to a backed-up state. | [CLI_MANAGE_database_restore.md](CLI_MANAGE_database_restore.md) |
| `prune` | Removes recorded work allocations whose folders hold no file, deleting each row and its empty folder; folders holding any file and folders no allocation records stay. Use when `manage harness status` counts unbound work allocations that were never used. | [CLI_MANAGE_database_prune.md](CLI_MANAGE_database_prune.md) |
| `schema` | Regenerates or checks docs/DB_SCHEMA_KAIZEN.md against the schema declarations without changing the live database; with --projects, run from Kaizen, also brings every registered project's control database to the current schema and writes its schema pages. Use after a schema declaration changes. | [CLI_MANAGE_database_schema.md](CLI_MANAGE_database_schema.md) |
