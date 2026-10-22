# `kaizen_components/savmi`

[Up: `kaizen_components`](../kaizen_components.md) · [Codebase wiki](../CODEBASE_WIKI.md)

SAVMI command surface: the five-family `family area verb` public CLI.

## Folders

- [`kaizen_components/savmi/catalogue`](savmi/catalogue.md): The SAVMI word catalogue serves text from each feature's languages/&lt;language>/.
- [`kaizen_components/savmi/languages`](savmi/languages.md)

## Files

- `__init__.py`: SAVMI command surface: the five-family `family area verb` public CLI.
- `annotation_support.py`: Savmi annotation support.
- `batch.py`: Batch input: many requests of one effect leaf in one call, from a file holding one strict JSON object per line.
- `choice_contract.py`: Closed CLI value domains, declared from their validating owners rather than help prose.
- `choice_translation.py`: Normalize declared finite values and describe those same choices in active-language help.
- `contract.py`: Pure SAVMI contract assembly and public command vocabulary.
- `entrypoint.py`: The CLI entry point and source-lock record handlers used by SAVMI services.
- `help_text.py`: Hierarchical SAVMI help, rendered from the leaf contract through the word catalogue.
- `input_fields.py`: Shared CLI input field declarations.
- `input_translation.py`: Declared CLI field aliases; opaque caller data never participates in translation.
- `input_types.py`: Shared CLI input contract types.
- `leaf_inputs.py`: Declared `--input_json` body fields per leaf, so help states the whole contract a call must meet.
- `lifecycle_reads.py`: Savmi lifecycle reads.
- `parser.py`: Exact three-selector parsing for the SAVMI surface.
- `request.py`: Savmi request.
- `runner.py`: SAVMI execution front end: parse, help, and lazy service dispatch.
- `search_filters.py`: The two search flags every read leaf admits and most stores cannot apply themselves.
- `service_errors.py`: Savmi service errors.
- `surface.py`: Command declarations for SAVMI family components.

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
- [`kaizen.py manage cli`](../../CLI/MANAGE/cli/CLI_MANAGE_cli.md)
- [`kaizen.py manage configuration`](../../CLI/MANAGE/configuration/CLI_MANAGE_configuration.md)
- [`kaizen.py manage database`](../../CLI/MANAGE/database/CLI_MANAGE_database.md)
- [`kaizen.py manage definitions`](../../CLI/MANAGE/definitions/CLI_MANAGE_definitions.md)
- [`kaizen.py manage engines`](../../CLI/MANAGE/engines/CLI_MANAGE_engines.md)
- [`kaizen.py manage evidence`](../../CLI/MANAGE/evidence/CLI_MANAGE_evidence.md)
- [`kaizen.py manage fleet`](../../CLI/MANAGE/fleet/CLI_MANAGE_fleet.md)
- [`kaizen.py manage gotcha`](../../CLI/MANAGE/gotcha/CLI_MANAGE_gotcha.md)
- [`kaizen.py manage graph`](../../CLI/MANAGE/graph/CLI_MANAGE_graph.md)
- [`kaizen.py manage gui`](../../CLI/MANAGE/gui/CLI_MANAGE_gui.md)
- [`kaizen.py manage harness`](../../CLI/MANAGE/harness/CLI_MANAGE_harness.md)
- [`kaizen.py manage intake`](../../CLI/MANAGE/intake/CLI_MANAGE_intake.md)
- [`kaizen.py manage kaizen_session`](../../CLI/MANAGE/kaizen_session/CLI_MANAGE_kaizen_session.md)
- [`kaizen.py manage languages`](../../CLI/MANAGE/languages/CLI_MANAGE_languages.md)
- [`kaizen.py manage model`](../../CLI/MANAGE/model/CLI_MANAGE_model.md)
- [`kaizen.py manage profile`](../../CLI/MANAGE/profile/CLI_MANAGE_profile.md)
- [`kaizen.py manage projects`](../../CLI/MANAGE/projects/CLI_MANAGE_projects.md)
- [`kaizen.py manage provider_session`](../../CLI/MANAGE/provider_session/CLI_MANAGE_provider_session.md)
- [`kaizen.py manage report`](../../CLI/MANAGE/report/CLI_MANAGE_report.md)
- [`kaizen.py manage rules`](../../CLI/MANAGE/rules/CLI_MANAGE_rules.md)
- [`kaizen.py manage runtime`](../../CLI/MANAGE/runtime/CLI_MANAGE_runtime.md)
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

- [`kaizen_components`](../kaizen_components.md): 72
- [`kaizen_components/reprose_engine/controllers`](reprose_engine/controllers.md): 1

## Calls from other folders, as caller and callee pairs

- [`tests/records`](../tests/records.md): 1104
- [`kaizen_components/manage`](manage.md): 138
- [`kaizen_components/scope`](scope.md): 54
- [`kaizen_components/adapt`](adapt.md): 46
- [`kaizen_components/improve`](improve.md): 28
- [`kaizen_components/verify`](verify.md): 28
- [`kaizen_components/orchestration`](orchestration.md): 20
- [`kaizen_components`](../kaizen_components.md): 18
- [`tests/reprose`](../tests/reprose.md): 18
- [`kaizen_components/reprose_engine/campaign`](reprose_engine/campaign.md): 13
- [`setup`](../setup.md): 13
- [`tests`](../tests.md): 10
- [`(root)`](../CODEBASE_WIKI.md): 1
- [`kaizen_components/reprose_engine/conformance`](reprose_engine/conformance.md): 1
- [`kaizen_components/reprose_engine/controllers`](reprose_engine/controllers.md): 1
