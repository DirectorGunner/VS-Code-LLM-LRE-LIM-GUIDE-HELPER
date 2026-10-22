# `kaizen_components/session_record_store`

[Up: `kaizen_components`](../kaizen_components.md) · [Codebase wiki](../CODEBASE_WIKI.md)

The session record store: lifecycle, records and timeline, mode profiles, and reads.

## Folders

- [`kaizen_components/session_record_store/languages`](session_record_store/languages.md): Language text owned by kaizen_components/session_record_store.

## Files

- `__init__.py`: The session record store: lifecycle, records and timeline, mode profiles, and reads.
- `mode_profiles.py`: Owner mode profiles: list, show, and set, with the default plan profile seeded on first read.
- `records_and_timeline.py`: Session instructions, approvals, attachment, vendor roots, and the session timeline read.
- `session_lifecycle.py`: Session start and reopen, the node fence, and the approval row writers.
- `session_reads.py`: Bounded reads and the owner-settable mutation over the Kaizen-driven session chain.

## Command areas whose handler reaches this folder

- [`kaizen.py manage kaizen_session`](../../CLI/MANAGE/kaizen_session/CLI_MANAGE_kaizen_session.md)
- [`kaizen.py manage profile`](../../CLI/MANAGE/profile/CLI_MANAGE_profile.md)

## Calls into other folders, as caller and callee pairs

- [`kaizen_components`](../kaizen_components.md): 74
- [`kaizen_components/database_lifecycle`](database_lifecycle.md): 28
- [`kaizen_components/schemas`](schemas.md): 6
- [`kaizen_components/orchestration`](orchestration.md): 3
- [`kaizen_components/fleet`](fleet.md): 1

## Calls from other folders, as caller and callee pairs

- [`kaizen_components/orchestration/supervision`](orchestration/supervision.md): 10
- [`kaizen_components/orchestration/approval_lifecycle`](orchestration/approval_lifecycle.md): 5
- [`kaizen_components/manage`](manage.md): 3
- [`tests/records`](../tests/records.md): 3
- [`kaizen_components/orchestration`](orchestration.md): 1
