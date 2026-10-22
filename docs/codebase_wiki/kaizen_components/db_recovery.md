# `kaizen_components/db_recovery`

[Up: `kaizen_components`](../kaizen_components.md) · [Codebase wiki](../CODEBASE_WIKI.md)

Verified database restore: its read-only planning half and its apply half (plan tasks 2.2, 2.3).

## Folders

- [`kaizen_components/db_recovery/languages`](db_recovery/languages.md): Language text owned by kaizen_components/db_recovery.

## Files

- `__init__.py`: Verified database restore: its read-only planning half and its apply half (plan tasks 2.2, 2.3).
- `apply.py`: Execute a confirmed restore plan.
- `backup_root.py`: Rooted confinement of a caller-supplied backup directory.
- `planning.py`: Assemble the canonical, hash-confirmable restore plan.
- `process_absence.py`: Proof that nothing is holding the databases a restore would replace.
- `rescue.py`: The rescue ladder: a fresh snapshot, a validated rollback, and a terminal state.
- `spec_bundles.py`: Verify and install complete specification bundles with their restored control records.
- `staging.py`: Same-volume staging, exact sidecar cleanup, and the one-attempt cutover.
- `verification.py`: Manifest, content-hash, integrity, and schema verification for a restore plan.

## Command areas whose handler reaches this folder

- [`kaizen.py manage database`](../../CLI/MANAGE/database/CLI_MANAGE_database.md)

## Calls into other folders, as caller and callee pairs

- [`kaizen_components`](../kaizen_components.md): 62
- [`kaizen_components/design_specs`](design_specs.md): 12
- [`kaizen_components/orchestration`](orchestration.md): 2
- [`kaizen_components/database_lifecycle`](database_lifecycle.md): 1

## Calls from other folders, as caller and callee pairs

- [`tests/records`](../tests/records.md): 26
- [`kaizen_components/manage`](manage.md): 3
- [`kaizen_components/database_lifecycle`](database_lifecycle.md): 2
