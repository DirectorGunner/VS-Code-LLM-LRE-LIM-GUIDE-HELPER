# `kaizen_components/session_import`

[Up: `kaizen_components`](../kaizen_components.md) · [Codebase wiki](../CODEBASE_WIKI.md)

Provider transcript import: pure parsers, registered sessions, incremental reconcile.

## Folders

- [`kaizen_components/session_import/claude_code`](session_import/claude_code.md): claude_code transcript parsing and persistence.
- [`kaizen_components/session_import/codex`](session_import/codex.md): codex transcript parsing and persistence.
- [`kaizen_components/session_import/languages`](session_import/languages.md): Language text owned by kaizen_components/session_import.

## Files

- `__init__.py`: Provider transcript import: pure parsers, registered sessions, incremental reconcile.
- `admission.py`: Shape admission and value validation for provider transcript sources.
- `campaign_groups.py`: Typed campaign membership with atomic relocation of intact provider evidence.
- `campaign_links.py`: Preserve the resolution of Codex's optional cross-record compaction links.
- `campaign_migration.py`: Typed preview/apply command for separating registered campaign evidence.
- `campaign_move.py`: Lossless provider evidence relocation inside the caller's transaction.
- `campaign_schema.py`: Campaign-only copies of provider evidence shapes and typed relocation receipts.
- `families.py`: Cross-provider record classification, so one timeline read spans both provider planes.
- `group_assignment.py`: Associate imported source metadata with an existing campaign, including restarts.
- `group_reads.py`: Logical campaign views retaining original transcript identities and locators.
- `group_schema.py`: Logical campaign runs and verified membership over retained provider transcripts.
- `imports.py`: Register a provider transcript and reconcile its appended bytes into the session plane.
- `parsed.py`: The normalized shape a parser returns and a writer consumes.
- `parsers.py`: Provider parser dispatch.
- `schema.py`: Typed schema for provider transcript import.
- `schema_admission.py`: Admit provider import writes against their own schema dependencies without migration.
- `session_reads.py`: Bounded reads over the provider session plane: ``check`` and ``search``.
- `session_search.py`: Bounded literal search over retained provider text and its source locators.
- `source_paths.py`: Admit declared-root sources and provider-specific user transcript directories.
- `storage.py`: Resolve provider source identity and route its closed evidence-table family.
- `verification.py`: The append-only prefix contract for an observed transcript.
- `writer_support.py`: Shared row construction for the provider session writers.

## Command areas whose handler reaches this folder

- [`kaizen.py manage provider_session`](../../CLI/MANAGE/provider_session/CLI_MANAGE_provider_session.md)

## Calls into other folders, as caller and callee pairs

- [`kaizen_components`](../kaizen_components.md): 97
- [`kaizen_components/database_lifecycle`](database_lifecycle.md): 18
- [`kaizen_components/doctrine`](doctrine.md): 1

## Calls from other folders, as caller and callee pairs

- [`tests/records`](../tests/records.md): 119
- [`kaizen_components/manage`](manage.md): 5
- [`kaizen_components/database_lifecycle`](database_lifecycle.md): 1
- [`tests`](../tests.md): 1
