# `kaizen_components/adapt`

[Up: `kaizen_components`](../kaizen_components.md) · [Codebase wiki](../CODEBASE_WIKI.md)

No package docstring says what this folder is for.

## Folders

- [`kaizen_components/adapt/languages`](adapt/languages.md)

## Files

- `__init__.py`
- `blocker_records.py`: Normalized blocker conditions and their append-only transitions.
- `completion_authority.py`: Adapt completion authority.
- `completion_questions.py`: Completion question aliases declared by installed Adapt language packages.
- `delegation_payload.py`: Validate delegation inputs and assemble bounded progressive-disclosure bodies.
- `delegation_records.py`: Persist specification-bound requests and transactionally paired delegation results.
- `goal_lifecycle.py`: Adapt goal lifecycle.
- `inputs.py`: Adapt family CLI input contracts.
- `learning_records.py`: Adapt learning records.
- `plan_lifecycle.py`: Adapt plan lifecycle.
- `plan_resume.py`: Read-only continuation for an explicitly selected standalone plan.
- `program_lifecycle.py`: Adapt program lifecycle.
- `program_resume.py`: Program continuation: the resume note appended as a checkpoint, the bounded resume that derives the next ready work from the live states of the program's members, and the discovery of a plan group in its program's order.
- `service.py`: ADAPT family services: execution lifecycle bound to the existing stores.
- `situation_report.py`: The situation report: the current state of the ADAPT cycle around one goal, program, plan, or research record, computed from record states in one read, and the search that lists the records it accepts.
- `source_evidence.py`: Adapt source evidence.
- `source_records.py`: Adapt source records.
- `surface.py`: Adapt family: nouns, verbs, admitted arguments, and leaf metadata.
- `task_completion_check.py`: The file check `adapt task complete` runs against a task's declared action before the task is written completed.
- `task_lifecycle.py`: Adapt task lifecycle.
- `task_recycle.py`: The recycle move a delete task's completion performs: the target goes into the plan folder's recycle/, never away.

## Command areas whose handler reaches this folder

- [`kaizen.py adapt annotation`](../../CLI/ADAPT/annotation/CLI_ADAPT_annotation.md)
- [`kaizen.py adapt blocker`](../../CLI/ADAPT/blocker/CLI_ADAPT_blocker.md)
- [`kaizen.py adapt delegation`](../../CLI/ADAPT/delegation/CLI_ADAPT_delegation.md)
- [`kaizen.py adapt goal`](../../CLI/ADAPT/goal/CLI_ADAPT_goal.md)
- [`kaizen.py adapt gotcha`](../../CLI/ADAPT/gotcha/CLI_ADAPT_gotcha.md)
- [`kaizen.py adapt learning`](../../CLI/ADAPT/learning/CLI_ADAPT_learning.md)
- [`kaizen.py adapt plan`](../../CLI/ADAPT/plan/CLI_ADAPT_plan.md)
- [`kaizen.py adapt program`](../../CLI/ADAPT/program/CLI_ADAPT_program.md)
- [`kaizen.py adapt research`](../../CLI/ADAPT/research/CLI_ADAPT_research.md)
- [`kaizen.py adapt situation`](../../CLI/ADAPT/situation/CLI_ADAPT_situation.md)
- [`kaizen.py adapt source`](../../CLI/ADAPT/source/CLI_ADAPT_source.md)
- [`kaizen.py adapt task`](../../CLI/ADAPT/task/CLI_ADAPT_task.md)

## Calls into other folders, as caller and callee pairs

- [`kaizen_components`](../kaizen_components.md): 261
- [`kaizen_components/savmi`](savmi.md): 43
- [`kaizen_components/database_lifecycle`](database_lifecycle.md): 42
- [`kaizen_components/savmi/catalogue`](savmi/catalogue.md): 3

## Calls from other folders, as caller and callee pairs

- [`tests/records`](../tests/records.md): 168
