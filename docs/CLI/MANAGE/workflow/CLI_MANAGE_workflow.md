# kaizen.py manage workflow

Workflow registry: register and reconcile. Executing a workflow is ADAPT.

Open a verb page for its complete command reference.

| Verb | Purpose | Open |
| --- | --- | --- |
| `search` | Lists the registered workflows, or those matching text. Use when finding a workflow id to run or inspect. | [CLI_MANAGE_workflow_search.md](CLI_MANAGE_workflow_search.md) |
| `return` | Returns one registered workflow by id with its path, hash and notes. Use when inspecting a workflow before running it. | [CLI_MANAGE_workflow_return.md](CLI_MANAGE_workflow_return.md) |
| `register` | Registers a ComfyUI prompt graph JSON file as a hashed workflow artifact after proving it parses, optionally tied to a task. Use when a new image or media workflow should become runnable. | [CLI_MANAGE_workflow_register.md](CLI_MANAGE_workflow_register.md) |
| `reconcile` | Probes the ComfyUI endpoint and validates every registered workflow graph against its live node inventory, reporting each graph the server refuses. Use after updating ComfyUI or its custom nodes. | [CLI_MANAGE_workflow_reconcile.md](CLI_MANAGE_workflow_reconcile.md) |
