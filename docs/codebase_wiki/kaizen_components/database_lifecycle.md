# `kaizen_components/database_lifecycle`

[Up: `kaizen_components`](../kaizen_components.md) · [Codebase wiki](../CODEBASE_WIKI.md)

Static implementation modules for db.

## Folders

- [`kaizen_components/database_lifecycle/languages`](database_lifecycle/languages.md): Language text owned by kaizen_components/database_lifecycle.

## Files

- `__init__.py`: Static implementation modules for db.
- `backup_snapshot.py`: Read-only control snapshotting, shard snapshot routing, and the hash-manifested backup format.
- `integrity_report.py`: Descriptor registry and three-domain partition for the versioned ``IntegrityReport``.
- `queries_and_integrity.py`: Bounded top-level function fragments for kaizen_components.db.
- `schema_connections.py`: Control database connections, timestamps, and record ids.
- `schema_difference.py`: Classify the difference between the engine's declared control schema and a live database.
- `schema_initialize.py`: The reconcile: create, index, and stamp the control database in one transaction.
- `schema_lifecycle.py`: Schema status and the write admission gate of the control database.
- `schema_settings.py`: Durable key/value settings in db_settings, including the active embedding model.
- `spec_backup.py`: Copy retained specification bytes selected by an immutable control snapshot.
- `write_sanitization.py`: Write sanitization: the bare minimum at EVERY database write.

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
- [`kaizen.py improve annotation`](../../CLI/IMPROVE/annotation/CLI_IMPROVE_annotation.md)
- [`kaizen.py improve blocker_eval`](../../CLI/IMPROVE/blocker_eval/CLI_IMPROVE_blocker_eval.md)
- [`kaizen.py improve lab`](../../CLI/IMPROVE/lab/CLI_IMPROVE_lab.md)
- [`kaizen.py improve lab_case`](../../CLI/IMPROVE/lab_case/CLI_IMPROVE_lab_case.md)
- [`kaizen.py improve retrospective`](../../CLI/IMPROVE/retrospective/CLI_IMPROVE_retrospective.md)
- [`kaizen.py manage annotation`](../../CLI/MANAGE/annotation/CLI_MANAGE_annotation.md)
- [`kaizen.py manage bootstrap`](../../CLI/MANAGE/bootstrap/CLI_MANAGE_bootstrap.md)
- [`kaizen.py manage configuration`](../../CLI/MANAGE/configuration/CLI_MANAGE_configuration.md)
- [`kaizen.py manage database`](../../CLI/MANAGE/database/CLI_MANAGE_database.md)
- [`kaizen.py manage definitions`](../../CLI/MANAGE/definitions/CLI_MANAGE_definitions.md)
- [`kaizen.py manage evidence`](../../CLI/MANAGE/evidence/CLI_MANAGE_evidence.md)
- [`kaizen.py manage gotcha`](../../CLI/MANAGE/gotcha/CLI_MANAGE_gotcha.md)
- [`kaizen.py manage graph`](../../CLI/MANAGE/graph/CLI_MANAGE_graph.md)
- [`kaizen.py manage harness`](../../CLI/MANAGE/harness/CLI_MANAGE_harness.md)
- [`kaizen.py manage intake`](../../CLI/MANAGE/intake/CLI_MANAGE_intake.md)
- [`kaizen.py manage kaizen_session`](../../CLI/MANAGE/kaizen_session/CLI_MANAGE_kaizen_session.md)
- [`kaizen.py manage model`](../../CLI/MANAGE/model/CLI_MANAGE_model.md)
- [`kaizen.py manage profile`](../../CLI/MANAGE/profile/CLI_MANAGE_profile.md)
- [`kaizen.py manage projects`](../../CLI/MANAGE/projects/CLI_MANAGE_projects.md)
- [`kaizen.py manage provider_session`](../../CLI/MANAGE/provider_session/CLI_MANAGE_provider_session.md)
- [`kaizen.py manage report`](../../CLI/MANAGE/report/CLI_MANAGE_report.md)
- [`kaizen.py manage rules`](../../CLI/MANAGE/rules/CLI_MANAGE_rules.md)
- [`kaizen.py manage skills`](../../CLI/MANAGE/skills/CLI_MANAGE_skills.md)
- [`kaizen.py manage vector`](../../CLI/MANAGE/vector/CLI_MANAGE_vector.md)
- [`kaizen.py manage workflow`](../../CLI/MANAGE/workflow/CLI_MANAGE_workflow.md)
- [`kaizen.py scope annotation`](../../CLI/SCOPE/annotation/CLI_SCOPE_annotation.md)
- [`kaizen.py scope answer`](../../CLI/SCOPE/answer/CLI_SCOPE_answer.md)
- [`kaizen.py scope goal`](../../CLI/SCOPE/goal/CLI_SCOPE_goal.md)
- [`kaizen.py scope plan`](../../CLI/SCOPE/plan/CLI_SCOPE_plan.md)
- [`kaizen.py scope program`](../../CLI/SCOPE/program/CLI_SCOPE_program.md)
- [`kaizen.py scope question`](../../CLI/SCOPE/question/CLI_SCOPE_question.md)
- [`kaizen.py scope research`](../../CLI/SCOPE/research/CLI_SCOPE_research.md)
- [`kaizen.py scope source`](../../CLI/SCOPE/source/CLI_SCOPE_source.md)
- [`kaizen.py scope task`](../../CLI/SCOPE/task/CLI_SCOPE_task.md)
- [`kaizen.py verify annotation`](../../CLI/VERIFY/annotation/CLI_VERIFY_annotation.md)
- [`kaizen.py verify audit`](../../CLI/VERIFY/audit/CLI_VERIFY_audit.md)
- [`kaizen.py verify configuration`](../../CLI/VERIFY/configuration/CLI_VERIFY_configuration.md)
- [`kaizen.py verify database`](../../CLI/VERIFY/database/CLI_VERIFY_database.md)
- [`kaizen.py verify delegation`](../../CLI/VERIFY/delegation/CLI_VERIFY_delegation.md)
- [`kaizen.py verify learned`](../../CLI/VERIFY/learned/CLI_VERIFY_learned.md)
- [`kaizen.py verify research`](../../CLI/VERIFY/research/CLI_VERIFY_research.md)
- [`kaizen.py verify skill`](../../CLI/VERIFY/skill/CLI_VERIFY_skill.md)
- [`kaizen.py verify source`](../../CLI/VERIFY/source/CLI_VERIFY_source.md)
- [`kaizen.py verify test`](../../CLI/VERIFY/test/CLI_VERIFY_test.md)

## Calls into other folders, as caller and callee pairs

- [`kaizen_components`](../kaizen_components.md): 102
- [`kaizen_components/design_specs`](design_specs.md): 6
- [`kaizen_components/db_recovery`](db_recovery.md): 2
- [`kaizen_components/code_vectors`](code_vectors.md): 1
- [`kaizen_components/manage`](manage.md): 1
- [`kaizen_components/session_import`](session_import.md): 1

## Calls from other folders, as caller and callee pairs

- [`kaizen_components`](../kaizen_components.md): 118
- [`kaizen_components/manage`](manage.md): 68
- [`kaizen_components/scope`](scope.md): 67
- [`kaizen_components/doctrine`](doctrine.md): 48
- [`kaizen_components/adapt`](adapt.md): 42
- [`kaizen_components/session_record_store`](session_record_store.md): 28
- [`kaizen_components/improve`](improve.md): 26
- [`kaizen_components/code_vectors`](code_vectors.md): 23
- [`kaizen_components/orchestration/supervision`](orchestration/supervision.md): 23
- [`tests/knowledge_graph`](../tests/knowledge_graph.md): 21
- [`kaizen_components/session_import`](session_import.md): 18
- [`kaizen_components/verify`](verify.md): 18
- [`kaizen_components/orchestration`](orchestration.md): 17
- [`tests/records`](../tests/records.md): 16
- [`kaizen_components/comfyui_workflows`](comfyui_workflows.md): 14
- [`kaizen_components/orchestration/approval_lifecycle`](orchestration/approval_lifecycle.md): 10
- [`kaizen_components/verify/code_audit`](verify/code_audit.md): 9
- [`kaizen_components/skill_context_management`](skill_context_management.md): 7
- [`kaizen_components/design_specs`](design_specs.md): 5
- [`kaizen_components/fleet`](fleet.md): 5
- [`kaizen_components/orchestration/policy_snapshots`](orchestration/policy_snapshots.md): 5
- [`kaizen_components/fleet/coordination_store`](fleet/coordination_store.md): 4
- [`kaizen_components/composer_profile_persistence`](composer_profile_persistence.md): 3
- [`kaizen_components/db_recovery`](db_recovery.md): 1
- [`kaizen_components/fleet/coordination_leases`](fleet/coordination_leases.md): 1
- [`tests`](../tests.md): 1
