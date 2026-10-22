# `kaizen_components/reprose_engine/coordination`

[Up: `kaizen_components/reprose_engine`](../reprose_engine.md) · [Codebase wiki](../../CODEBASE_WIKI.md)

Continuous scheduling over the campaign database: workers that each claim one task at a time, the runner protocol and its cleanup, and patch validation.

## Files

- `__init__.py`: Continuous scheduling over the campaign database: workers that each claim one task at a time, the runner protocol and its cleanup, and patch validation.
- `call_activity.py`: Validate negotiated provider-call transitions independently of task retirement.
- `claim_allocation.py`: Canonical packet bytes, returned-patch validation and prelint for one claimed file.
- `patch_validation.py`: Admit one runner's patches against the packet it claimed.
- `runner_cleanup.py`: Owned runner-process and scheduler teardown helpers.
- `runner_protocol.py`: Neutral, bounded JSONL transport for external reprose runners.
- `scheduler.py`: Run a campaign shard's workers continuously over the campaign database: a worker that finishes one file claims the next at once.
- `scheduler_commands.py`: Parse the scheduler run command: one controller whose workers work a campaign shard through the campaign database.
- `scheduler_run.py`: The run of the Reprose scheduler: one claimed task through its runner client, or one conformance step through the pipeline with the worker's model caller, the workers that run until the shard has no work left, and the drain that ends claiming.
- `scheduler_settings.py`: Bounded scheduler settings and the claimed-task record a worker carries.
- `scheduler_shared.py`: The members the ReproseScheduler parts share, declared once so a type checker can follow them from part to part.
- `scheduler_teardown.py`: Bounded cancellation and cleanup for scheduler-owned lanes.
- `task_execution.py`: Bind, submit, resolve, finish and return the runner task of one claimed file.
- `unit_passes.py`: Two passes over a file's authoring units.

## Calls into other folders, as caller and callee pairs

- [`kaizen_components`](../../kaizen_components.md): 30
- [`kaizen_components/reprose_engine/database`](database.md): 18
- [`kaizen_components/reprose_engine/campaign`](campaign.md): 12
- [`kaizen_components/reprose_engine`](../reprose_engine.md): 7
- [`kaizen_components/reprose_engine/analysis`](analysis.md): 4
- [`kaizen_components/reprose_engine/monitor`](monitor.md): 4
- [`kaizen_components/reprose_engine/runners`](runners.md): 2
- [`kaizen_components/reprose_engine/conformance`](conformance.md): 1
- [`kaizen_components/reprose_engine/verification`](verification.md): 1

## Calls from other folders, as caller and callee pairs

- [`tests/reprose`](../../tests/reprose.md): 61
- [`kaizen_components/reprose_engine/monitor`](monitor.md): 7
- [`kaizen_components/reprose_engine/runners`](runners.md): 2
