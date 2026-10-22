# `kaizen_components/skill_management`

[Up: `kaizen_components`](../kaizen_components.md) · [Codebase wiki](../CODEBASE_WIKI.md)

Public facade for Agent Kaizen's explicit, project-scoped skill management.

## Folders

- [`kaizen_components/skill_management/languages`](skill_management/languages.md): Language text owned by kaizen_components/skill_management.

## Files

- `__init__.py`: Public facade for Agent Kaizen's explicit, project-scoped skill management.
- `core.py`: Shared path, hashing, and write primitives for skill management.
- `discovery.py`: Explicit project/store skill discovery and host-surface classification.
- `indexing.py`: The generated skills-store index with read-only status and plan and confirmed apply.
- `links.py`: Project skill-link status, surface parity, deterministic planning, and confirmed apply.
- `pair.py`: The portable dual-database CONSUMER contract.
- `status.py`: Aggregate read-only validation status for skill validation and operator diagnostics.
- `validation.py`: Stdlib-only skill package records: each package's metadata and hashes.

## Command areas whose handler reaches this folder

- [`kaizen.py manage skills`](../../CLI/MANAGE/skills/CLI_MANAGE_skills.md)
- [`kaizen.py scope plan`](../../CLI/SCOPE/plan/CLI_SCOPE_plan.md)
- [`kaizen.py scope research`](../../CLI/SCOPE/research/CLI_SCOPE_research.md)
- [`kaizen.py scope task`](../../CLI/SCOPE/task/CLI_SCOPE_task.md)
- [`kaizen.py verify skill`](../../CLI/VERIFY/skill/CLI_VERIFY_skill.md)

## Calls into other folders, as caller and callee pairs

- [`kaizen_components`](../kaizen_components.md): 42

## Calls from other folders, as caller and callee pairs

- [`tests/records`](../tests/records.md): 26
- [`kaizen_components/skill_context_management`](skill_context_management.md): 13
- [`kaizen_components/manage`](manage.md): 8
- [`kaizen_components`](../kaizen_components.md): 1
