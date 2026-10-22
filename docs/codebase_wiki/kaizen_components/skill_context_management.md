# `kaizen_components/skill_context_management`

[Up: `kaizen_components`](../kaizen_components.md) · [Codebase wiki](../CODEBASE_WIKI.md)

Static implementation modules for skill_context.

## Folders

- [`kaizen_components/skill_context_management/languages`](skill_context_management/languages.md): Language text owned by kaizen_components/skill_context_management.

## Files

- `__init__.py`: Static implementation modules for skill_context.
- `inventory.py`: Bounded skill_context implementation functions.
- `planning.py`: Bounded skill_context implementation functions.
- `status.py`: Bounded skill_context implementation functions.
- `sync.py`: Bounded skill_context implementation functions.

## Command areas whose handler reaches this folder

- [`kaizen.py manage skills`](../../CLI/MANAGE/skills/CLI_MANAGE_skills.md)
- [`kaizen.py verify skill`](../../CLI/VERIFY/skill/CLI_VERIFY_skill.md)

## Calls into other folders, as caller and callee pairs

- [`kaizen_components`](../kaizen_components.md): 29
- [`kaizen_components/skill_management`](skill_management.md): 13
- [`kaizen_components/database_lifecycle`](database_lifecycle.md): 7
- [`kaizen_components/manage`](manage.md): 1

## Calls from other folders, as caller and callee pairs

- [`tests/records`](../tests/records.md): 6
- [`kaizen_components/manage`](manage.md): 1
- [`kaizen_components/verify`](verify.md): 1
- [`tests`](../tests.md): 1
