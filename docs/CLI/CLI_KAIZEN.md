# Kaizen CLI Command Map

`kaizen.py` is the single deterministic CLI through which every agent host reads and writes Kaizen records. Its public surface is `kaizen.py <family> <area> <verb> [leaf flags]`: three selectors, matched by name in any letter case, never abbreviated. Help is hierarchical at every level (`kaizen.py scope --help`, `kaizen.py scope plan create --help`).

Open a family page for its areas, an area index to choose a verb and read its shared workflow, then the verb page for usage, arguments, examples, and recovery.

| Family | Use for | Open |
| --- | --- | --- |
| `scope` | Turn intent and evidence into plans. Iterative specification development, assumptions, acceptance criteria. | [CLI_SCOPE.md](SCOPE/CLI_SCOPE.md) |
| `adapt` | Change the system through bounded work. Execution, contracts, patches, scripts, artifacts. | [CLI_ADAPT.md](ADAPT/CLI_ADAPT.md) |
| `verify` | Decide whether the result works. Go/no-go result, proof, structured findings. | [CLI_VERIFY.md](VERIFY/CLI_VERIFY.md) |
| `manage` | Keep work data usable. Records, hashes, source locks, reports, policies and engines related to such. | [CLI_MANAGE.md](MANAGE/CLI_MANAGE.md) |
| `improve` | Decide what to improve next. Retrospective, next-cycle priorities, promoted work. | [CLI_IMPROVE.md](IMPROVE/CLI_IMPROVE.md) |

## SCOPE

- [annotation](SCOPE/annotation/CLI_SCOPE_annotation.md)
- [answer](SCOPE/answer/CLI_SCOPE_answer.md)
- [goal](SCOPE/goal/CLI_SCOPE_goal.md)
- [plan](SCOPE/plan/CLI_SCOPE_plan.md)
- [program](SCOPE/program/CLI_SCOPE_program.md)
- [question](SCOPE/question/CLI_SCOPE_question.md)
- [research](SCOPE/research/CLI_SCOPE_research.md)
- [skill](SCOPE/skill/CLI_SCOPE_skill.md)
- [source](SCOPE/source/CLI_SCOPE_source.md)
- [task](SCOPE/task/CLI_SCOPE_task.md)

## ADAPT

- [annotation](ADAPT/annotation/CLI_ADAPT_annotation.md)
- [blocker](ADAPT/blocker/CLI_ADAPT_blocker.md)
- [delegation](ADAPT/delegation/CLI_ADAPT_delegation.md)
- [goal](ADAPT/goal/CLI_ADAPT_goal.md)
- [gotcha](ADAPT/gotcha/CLI_ADAPT_gotcha.md)
- [learning](ADAPT/learning/CLI_ADAPT_learning.md)
- [plan](ADAPT/plan/CLI_ADAPT_plan.md)
- [program](ADAPT/program/CLI_ADAPT_program.md)
- [research](ADAPT/research/CLI_ADAPT_research.md)
- [situation](ADAPT/situation/CLI_ADAPT_situation.md)
- [source](ADAPT/source/CLI_ADAPT_source.md)
- [task](ADAPT/task/CLI_ADAPT_task.md)

## VERIFY

- [annotation](VERIFY/annotation/CLI_VERIFY_annotation.md)
- [audit](VERIFY/audit/CLI_VERIFY_audit.md)
- [configuration](VERIFY/configuration/CLI_VERIFY_configuration.md)
- [database](VERIFY/database/CLI_VERIFY_database.md)
- [delegation](VERIFY/delegation/CLI_VERIFY_delegation.md)
- [learned](VERIFY/learned/CLI_VERIFY_learned.md)
- [research](VERIFY/research/CLI_VERIFY_research.md)
- [skill](VERIFY/skill/CLI_VERIFY_skill.md)
- [source](VERIFY/source/CLI_VERIFY_source.md)
- [test](VERIFY/test/CLI_VERIFY_test.md)

## MANAGE

- [annotation](MANAGE/annotation/CLI_MANAGE_annotation.md)
- [bootstrap](MANAGE/bootstrap/CLI_MANAGE_bootstrap.md)
- [cli](MANAGE/cli/CLI_MANAGE_cli.md)
- [configuration](MANAGE/configuration/CLI_MANAGE_configuration.md)
- [database](MANAGE/database/CLI_MANAGE_database.md)
- [definitions](MANAGE/definitions/CLI_MANAGE_definitions.md)
- [engines](MANAGE/engines/CLI_MANAGE_engines.md)
- [evidence](MANAGE/evidence/CLI_MANAGE_evidence.md)
- [fleet](MANAGE/fleet/CLI_MANAGE_fleet.md)
- [gotcha](MANAGE/gotcha/CLI_MANAGE_gotcha.md)
- [graph](MANAGE/graph/CLI_MANAGE_graph.md)
- [gui](MANAGE/gui/CLI_MANAGE_gui.md)
- [harness](MANAGE/harness/CLI_MANAGE_harness.md)
- [intake](MANAGE/intake/CLI_MANAGE_intake.md)
- [kaizen_session](MANAGE/kaizen_session/CLI_MANAGE_kaizen_session.md)
- [languages](MANAGE/languages/CLI_MANAGE_languages.md)
- [model](MANAGE/model/CLI_MANAGE_model.md)
- [profile](MANAGE/profile/CLI_MANAGE_profile.md)
- [projects](MANAGE/projects/CLI_MANAGE_projects.md)
- [provider_session](MANAGE/provider_session/CLI_MANAGE_provider_session.md)
- [report](MANAGE/report/CLI_MANAGE_report.md)
- [rules](MANAGE/rules/CLI_MANAGE_rules.md)
- [runtime](MANAGE/runtime/CLI_MANAGE_runtime.md)
- [skills](MANAGE/skills/CLI_MANAGE_skills.md)
- [vector](MANAGE/vector/CLI_MANAGE_vector.md)
- [workflow](MANAGE/workflow/CLI_MANAGE_workflow.md)

## IMPROVE

- [annotation](IMPROVE/annotation/CLI_IMPROVE_annotation.md)
- [anti_pattern](IMPROVE/anti_pattern/CLI_IMPROVE_anti_pattern.md)
- [blocker_eval](IMPROVE/blocker_eval/CLI_IMPROVE_blocker_eval.md)
- [irl](IMPROVE/irl/CLI_IMPROVE_irl.md)
- [lab](IMPROVE/lab/CLI_IMPROVE_lab.md)
- [lab_case](IMPROVE/lab_case/CLI_IMPROVE_lab_case.md)
- [retrospective](IMPROVE/retrospective/CLI_IMPROVE_retrospective.md)
