# `kaizen_components/comfyui_workflows`

[Up: `kaizen_components`](../kaizen_components.md) · [Codebase wiki](../CODEBASE_WIKI.md)

Static implementation modules for comfyui.

## Folders

- [`kaizen_components/comfyui_workflows/languages`](comfyui_workflows/languages.md): Language text owned by kaizen_components/comfyui_workflows.

## Files

- `__init__.py`: Static implementation modules for comfyui.
- `record_ops.py`: Generative-run records: write one run, read one back, list them, and replay or compare them.
- `workflow_run.py`: Workflow transport and recording: endpoint resolution, submit, wait, fetch, and the run record.

## Command areas whose handler reaches this folder

- [`kaizen.py manage workflow`](../../CLI/MANAGE/workflow/CLI_MANAGE_workflow.md)

## Calls into other folders, as caller and callee pairs

- [`kaizen_components`](../kaizen_components.md): 46
- [`kaizen_components/database_lifecycle`](database_lifecycle.md): 14
- [`kaizen_components/backends`](backends.md): 2
- [`kaizen_components/schemas`](schemas.md): 1

## Calls from other folders, as caller and callee pairs

- [`kaizen_components`](../kaizen_components.md): 19
- [`kaizen_components/manage`](manage.md): 6
- [`tests/records`](../tests/records.md): 1
