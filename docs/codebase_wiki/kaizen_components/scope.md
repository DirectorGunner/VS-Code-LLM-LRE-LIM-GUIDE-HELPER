# `kaizen_components/scope`

[Up: `kaizen_components`](../kaizen_components.md) · [Codebase wiki](../CODEBASE_WIKI.md)

No package docstring says what this folder is for.

## Folders

- [`kaizen_components/scope/languages`](scope/languages.md)

## Files

- `__init__.py`
- `draft_check.py`: Judge a draft as a file: every problem at once, each with its line, key, rule and fix.
- `draft_file.py`: The draft of a plan's tasks, or of tasks to insert into a plan: DRAFT.jsonl in a work folder, one task per line.
- `draft_promote.py`: Promote a draft: a new plan with the owner's approval recorded, or each line's task inserted into its plan.
- `draft_verbs.py`: The scope plan draft_ verbs that edit, judge, show and repair a draft; draft_promote lives in draft_promote.
- `goal_authoring.py`: Scope goal authoring.
- `inputs.py`: Scope family CLI input contracts.
- `plan_authoring.py`: Scope plan authoring.
- `plan_qa_records.py`: One-row-per-question plan-QA lifecycle anchored to the goal, program, plan or research record it is asked of.
- `plan_request_routes.py`: Turn a request file path into a checked, loaded payload before any plan writer runs.
- `program_authoring.py`: Scope program authoring.
- `rehash.py`: Scope rehash: restamp a program's, plan's, research record's or task's stored revision digests from its stored content, in place, as bounded maintenance of the computed columns only.
- `service.py`: SCOPE family services: SAVMI leaves bound to the existing planning stores.
- `source_records.py`: Scope source records.
- `surface.py`: Scope family: nouns, verbs, admitted arguments, and leaf metadata.
- `task_creation.py`: Scope task creation.
- `task_order_records.py`: Move tasks of one plan or delete one of them in the tasks table: the plan's task set is that table, read by plan_id and task_order, so neither writes a plan revision.
- `task_revision.py`: Scope task revision.
- `task_target_walk.py`: Refuse a task list whose targets cannot be right, before any plan write.
- `tasklist_revision.py`: Apply one TASKLIST_REVISION file to a plan's tasks.
- `unanswered_questions.py`: Read open-question snapshots, page terminal output, and export exclusive reports.
- `work_binding.py`: Bind a plan or research record created before work_path existed to its work folder, once.
- `work_initialization.py`: Allocate a plan's work folder and record its allocation.

## Command areas whose handler reaches this folder

- [`kaizen.py scope annotation`](../../CLI/SCOPE/annotation/CLI_SCOPE_annotation.md)
- [`kaizen.py scope answer`](../../CLI/SCOPE/answer/CLI_SCOPE_answer.md)
- [`kaizen.py scope goal`](../../CLI/SCOPE/goal/CLI_SCOPE_goal.md)
- [`kaizen.py scope plan`](../../CLI/SCOPE/plan/CLI_SCOPE_plan.md)
- [`kaizen.py scope program`](../../CLI/SCOPE/program/CLI_SCOPE_program.md)
- [`kaizen.py scope question`](../../CLI/SCOPE/question/CLI_SCOPE_question.md)
- [`kaizen.py scope research`](../../CLI/SCOPE/research/CLI_SCOPE_research.md)
- [`kaizen.py scope source`](../../CLI/SCOPE/source/CLI_SCOPE_source.md)
- [`kaizen.py scope task`](../../CLI/SCOPE/task/CLI_SCOPE_task.md)

## Calls into other folders, as caller and callee pairs

- [`kaizen_components`](../kaizen_components.md): 410
- [`kaizen_components/database_lifecycle`](database_lifecycle.md): 67
- [`kaizen_components/savmi`](savmi.md): 40
- [`kaizen_components/savmi/catalogue`](savmi/catalogue.md): 14
- [`kaizen_components/design_specs`](design_specs.md): 2
- [`kaizen_components/schemas`](schemas.md): 1
- [`kaizen_components/transcriptor`](transcriptor.md): 1

## Calls from other folders, as caller and callee pairs

- [`tests/records`](../tests/records.md): 278
- [`kaizen_components/design_specs`](design_specs.md): 1
- [`kaizen_components/doctrine`](doctrine.md): 1
