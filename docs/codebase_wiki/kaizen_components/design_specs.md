# `kaizen_components/design_specs`

[Up: `kaizen_components`](../kaizen_components.md) · [Codebase wiki](../CODEBASE_WIKI.md)

Managed, revision-bound design specification files and progressive disclosure.

## Folders

- [`kaizen_components/design_specs/languages`](design_specs/languages.md): Language text owned by kaizen_components/design_specs.

## Files

- `__init__.py`: Managed, revision-bound design specification files and progressive disclosure.
- `importing.py`: Plan-owned specification import through durable intent and the caller's write transaction.
- `journal.py`: Durable import receipts and recovery of provably operation-owned specification files.
- `provenance.py`: Validate selected Q&A identities and assemble an immutable specification bundle.
- `reading.py`: Read pinned specification indexes and verify managed bytes without expanding conditional prose.
- `references.py`: Typed specification references used by backup and artifact purge protection.
- `storage.py`: Confined immutable bundle installation and operation-owned file cleanup.
- `text.py`: Replaceable wording for managed design specification operations.
- `validation.py`: Capture a strict specification manifest and the exact file bytes admitted by it.

## Command areas whose handler reaches this folder

- [`kaizen.py manage database`](../../CLI/MANAGE/database/CLI_MANAGE_database.md)
- [`kaizen.py scope plan`](../../CLI/SCOPE/plan/CLI_SCOPE_plan.md)
- [`kaizen.py scope research`](../../CLI/SCOPE/research/CLI_SCOPE_research.md)

## Calls into other folders, as caller and callee pairs

- [`kaizen_components`](../kaizen_components.md): 12
- [`kaizen_components/database_lifecycle`](database_lifecycle.md): 5
- [`kaizen_components/scope`](scope.md): 1

## Calls from other folders, as caller and callee pairs

- [`tests/records`](../tests/records.md): 66
- [`kaizen_components/db_recovery`](db_recovery.md): 12
- [`kaizen_components/database_lifecycle`](database_lifecycle.md): 6
- [`kaizen_components`](../kaizen_components.md): 3
- [`kaizen_components/manage`](manage.md): 2
- [`kaizen_components/scope`](scope.md): 2
