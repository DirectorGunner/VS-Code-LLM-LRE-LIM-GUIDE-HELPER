# `kaizen_components/schemas`

[Up: `kaizen_components`](../kaizen_components.md) · [Codebase wiki](../CODEBASE_WIKI.md)

Schema-first output contracts for durable Kaizen records.

## Folders

- [`kaizen_components/schemas/languages`](schemas/languages.md): Language text owned by kaizen_components/schemas.

## Files

- `__init__.py`: Schema-first output contracts for durable Kaizen records.
- `registry.py`: Centralized record vocabularies and the compact schema registry.
- `registry_vocabulary.py`: Controlled vocabularies shared by the compact schema registry.
- `validator.py`: Dependency-light structural validator for durable Kaizen record payloads.

## Command areas whose handler reaches this folder

- [`kaizen.py adapt learning`](../../CLI/ADAPT/learning/CLI_ADAPT_learning.md)
- [`kaizen.py adapt source`](../../CLI/ADAPT/source/CLI_ADAPT_source.md)
- [`kaizen.py improve lab`](../../CLI/IMPROVE/lab/CLI_IMPROVE_lab.md)
- [`kaizen.py manage fleet`](../../CLI/MANAGE/fleet/CLI_MANAGE_fleet.md)
- [`kaizen.py manage model`](../../CLI/MANAGE/model/CLI_MANAGE_model.md)
- [`kaizen.py manage profile`](../../CLI/MANAGE/profile/CLI_MANAGE_profile.md)
- [`kaizen.py scope source`](../../CLI/SCOPE/source/CLI_SCOPE_source.md)
- [`kaizen.py verify audit`](../../CLI/VERIFY/audit/CLI_VERIFY_audit.md)
- [`kaizen.py verify delegation`](../../CLI/VERIFY/delegation/CLI_VERIFY_delegation.md)
- [`kaizen.py verify research`](../../CLI/VERIFY/research/CLI_VERIFY_research.md)
- [`kaizen.py verify source`](../../CLI/VERIFY/source/CLI_VERIFY_source.md)

## Calls into other folders, as caller and callee pairs

- [`kaizen_components`](../kaizen_components.md): 14

## Calls from other folders, as caller and callee pairs

- [`tests/records`](../tests/records.md): 8
- [`kaizen_components`](../kaizen_components.md): 6
- [`kaizen_components/session_record_store`](session_record_store.md): 6
- [`kaizen_components/fleet`](fleet.md): 2
- [`kaizen_components/fleet/coordination_store`](fleet/coordination_store.md): 2
- [`kaizen_components/orchestration/policy_snapshots`](orchestration/policy_snapshots.md): 2
- [`kaizen_components/comfyui_workflows`](comfyui_workflows.md): 1
- [`kaizen_components/improve`](improve.md): 1
- [`kaizen_components/scope`](scope.md): 1
- [`kaizen_components/verify`](verify.md): 1
