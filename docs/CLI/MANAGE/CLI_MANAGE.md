# kaizen.py manage

Manage family keeps work data usable. Records, hashes, source locks, reports, rules and definitions.

| Area | Use for | Open |
| --- | --- | --- |
| `annotation` | record an observation outside the current management work for later review | [CLI_MANAGE_annotation.md](annotation/CLI_MANAGE_annotation.md) |
| `bootstrap` | sync the docs/BOOTSTRAP.md template and project it with the published rules into AGENTS.md and CLAUDE.md | [CLI_MANAGE_bootstrap.md](bootstrap/CLI_MANAGE_bootstrap.md) |
| `cli` | manage the CLI surface | [CLI_MANAGE_cli.md](cli/CLI_MANAGE_cli.md) |
| `configuration` | manage the configuration.toml settings and generations | [CLI_MANAGE_configuration.md](configuration/CLI_MANAGE_configuration.md) |
| `database` | manage the control-database lifecycle and schema reference | [CLI_MANAGE_database.md](database/CLI_MANAGE_database.md) |
| `definitions` | Manage definitions through individual drafts and exact approved publication | [CLI_MANAGE_definitions.md](definitions/CLI_MANAGE_definitions.md) |
| `engines` | Kaizen engines for doing unique work | [CLI_MANAGE_engines.md](engines/CLI_MANAGE_engines.md) |
| `evidence` | Read retained evidence and domain receipts without changing their original provenance. Kinds are receipt, case and run. Retrieval confers no blocker or protected-domain ownership. | [CLI_MANAGE_evidence.md](evidence/CLI_MANAGE_evidence.md) |
| `fleet` | manage the fleet registry of machines | [CLI_MANAGE_fleet.md](fleet/CLI_MANAGE_fleet.md) |
| `gotcha` | create, revise, and purge GOTCHA lessons, each on the project owner's word | [CLI_MANAGE_gotcha.md](gotcha/CLI_MANAGE_gotcha.md) |
| `graph` | select, derive, search and return a project's knowledge graph, and generate its codebase wiki | [CLI_MANAGE_graph.md](graph/CLI_MANAGE_graph.md) |
| `gui` | open a Kaizen graphical user interface | [CLI_MANAGE_gui.md](gui/CLI_MANAGE_gui.md) |
| `harness` | manage harness related data | [CLI_MANAGE_harness.md](harness/CLI_MANAGE_harness.md) |
| `intake` | preserve structured sources, asset references and admission lineage | [CLI_MANAGE_intake.md](intake/CLI_MANAGE_intake.md) |
| `kaizen_session` | manage the Kaizen-driven conversation chain | [CLI_MANAGE_kaizen_session.md](kaizen_session/CLI_MANAGE_kaizen_session.md) |
| `languages` | generate the language map | [CLI_MANAGE_languages.md](languages/CLI_MANAGE_languages.md) |
| `model` | manage local models and remote model endpoints | [CLI_MANAGE_model.md](model/CLI_MANAGE_model.md) |
| `profile` | manage owner mode profiles | [CLI_MANAGE_profile.md](profile/CLI_MANAGE_profile.md) |
| `projects` | manage project Kaizen folders | [CLI_MANAGE_projects.md](projects/CLI_MANAGE_projects.md) |
| `provider_session` | manage observed third-party transcripts and campaign sessions | [CLI_MANAGE_provider_session.md](provider_session/CLI_MANAGE_provider_session.md) |
| `report` | create, search and return generated reports | [CLI_MANAGE_report.md](report/CLI_MANAGE_report.md) |
| `rules` | Manage rules through individual drafts and exact approved publication | [CLI_MANAGE_rules.md](rules/CLI_MANAGE_rules.md) |
| `runtime` | manage the runtime lifecycle | [CLI_MANAGE_runtime.md](runtime/CLI_MANAGE_runtime.md) |
| `skills` | manage the skill-store lifecycle | [CLI_MANAGE_skills.md](skills/CLI_MANAGE_skills.md) |
| `vector` | manage vector-store generations | [CLI_MANAGE_vector.md](vector/CLI_MANAGE_vector.md) |
| `workflow` | manage the workflow registry | [CLI_MANAGE_workflow.md](workflow/CLI_MANAGE_workflow.md) |

## `annotation`

- [`search`](annotation/CLI_MANAGE_annotation_search.md)
- [`return`](annotation/CLI_MANAGE_annotation_return.md)
- [`add`](annotation/CLI_MANAGE_annotation_add.md)
- [`revise`](annotation/CLI_MANAGE_annotation_revise.md)
- [`purge`](annotation/CLI_MANAGE_annotation_purge.md)

## `bootstrap`

- [`search`](bootstrap/CLI_MANAGE_bootstrap_search.md)
- [`return`](bootstrap/CLI_MANAGE_bootstrap_return.md)
- [`sync`](bootstrap/CLI_MANAGE_bootstrap_sync.md)
- [`render`](bootstrap/CLI_MANAGE_bootstrap_render.md)
- [`check`](bootstrap/CLI_MANAGE_bootstrap_check.md)

## `cli`

- [`help`](cli/CLI_MANAGE_cli_help.md)
- [`commands`](cli/CLI_MANAGE_cli_commands.md)

## `configuration`

- [`search`](configuration/CLI_MANAGE_configuration_search.md)
- [`return`](configuration/CLI_MANAGE_configuration_return.md)
- [`sync`](configuration/CLI_MANAGE_configuration_sync.md)
- [`prune`](configuration/CLI_MANAGE_configuration_prune.md)

## `database`

- [`reconcile`](database/CLI_MANAGE_database_reconcile.md)
- [`purge`](database/CLI_MANAGE_database_purge.md)
- [`backup`](database/CLI_MANAGE_database_backup.md)
- [`restore`](database/CLI_MANAGE_database_restore.md)
- [`prune`](database/CLI_MANAGE_database_prune.md)
- [`schema`](database/CLI_MANAGE_database_schema.md)

## `definitions`

- [`search`](definitions/CLI_MANAGE_definitions_search.md)
- [`return`](definitions/CLI_MANAGE_definitions_return.md)
- [`hash`](definitions/CLI_MANAGE_definitions_hash.md)
- [`create`](definitions/CLI_MANAGE_definitions_create.md)
- [`edit`](definitions/CLI_MANAGE_definitions_edit.md)
- [`sync`](definitions/CLI_MANAGE_definitions_sync.md)

## `engines`

- [`reprose`](engines/CLI_MANAGE_engines_reprose.md)

## `evidence`

- [`search`](evidence/CLI_MANAGE_evidence_search.md)
- [`return`](evidence/CLI_MANAGE_evidence_return.md)

## `fleet`

- [`search`](fleet/CLI_MANAGE_fleet_search.md)
- [`return`](fleet/CLI_MANAGE_fleet_return.md)
- [`register`](fleet/CLI_MANAGE_fleet_register.md)
- [`reconcile`](fleet/CLI_MANAGE_fleet_reconcile.md)

## `gotcha`

- [`search`](gotcha/CLI_MANAGE_gotcha_search.md)
- [`return`](gotcha/CLI_MANAGE_gotcha_return.md)
- [`create`](gotcha/CLI_MANAGE_gotcha_create.md)
- [`revise`](gotcha/CLI_MANAGE_gotcha_revise.md)
- [`purge`](gotcha/CLI_MANAGE_gotcha_purge.md)

## `graph`

- [`search`](graph/CLI_MANAGE_graph_search.md)
- [`return`](graph/CLI_MANAGE_graph_return.md)
- [`select`](graph/CLI_MANAGE_graph_select.md)
- [`rebuild`](graph/CLI_MANAGE_graph_rebuild.md)
- [`reconcile`](graph/CLI_MANAGE_graph_reconcile.md)
- [`wiki`](graph/CLI_MANAGE_graph_wiki.md)

## `gui`

- [`monitor`](gui/CLI_MANAGE_gui_monitor.md)
- [`explorer`](gui/CLI_MANAGE_gui_explorer.md)

## `harness`

- [`search`](harness/CLI_MANAGE_harness_search.md)
- [`return`](harness/CLI_MANAGE_harness_return.md)
- [`reconcile`](harness/CLI_MANAGE_harness_reconcile.md)
- [`status`](harness/CLI_MANAGE_harness_status.md)

## `intake`

- [`search`](intake/CLI_MANAGE_intake_search.md)
- [`return`](intake/CLI_MANAGE_intake_return.md)
- [`register`](intake/CLI_MANAGE_intake_register.md)
- [`stage`](intake/CLI_MANAGE_intake_stage.md)
- [`admit`](intake/CLI_MANAGE_intake_admit.md)
- [`reconcile`](intake/CLI_MANAGE_intake_reconcile.md)

## `kaizen_session`

- [`search`](kaizen_session/CLI_MANAGE_kaizen_session_search.md)
- [`check`](kaizen_session/CLI_MANAGE_kaizen_session_check.md)
- [`mutate`](kaizen_session/CLI_MANAGE_kaizen_session_mutate.md)

## `languages`

- [`map`](languages/CLI_MANAGE_languages_map.md)

## `model`

- [`search`](model/CLI_MANAGE_model_search.md)
- [`return`](model/CLI_MANAGE_model_return.md)
- [`register`](model/CLI_MANAGE_model_register.md)
- [`probe`](model/CLI_MANAGE_model_probe.md)
- [`reconcile`](model/CLI_MANAGE_model_reconcile.md)
- [`purge`](model/CLI_MANAGE_model_purge.md)

## `profile`

- [`search`](profile/CLI_MANAGE_profile_search.md)
- [`return`](profile/CLI_MANAGE_profile_return.md)
- [`create`](profile/CLI_MANAGE_profile_create.md)
- [`revise`](profile/CLI_MANAGE_profile_revise.md)
- [`select`](profile/CLI_MANAGE_profile_select.md)

## `projects`

- [`initialize`](projects/CLI_MANAGE_projects_initialize.md)

## `provider_session`

- [`search`](provider_session/CLI_MANAGE_provider_session_search.md)
- [`register`](provider_session/CLI_MANAGE_provider_session_register.md)
- [`group`](provider_session/CLI_MANAGE_provider_session_group.md)
- [`separate`](provider_session/CLI_MANAGE_provider_session_separate.md)
- [`check`](provider_session/CLI_MANAGE_provider_session_check.md)
- [`reconcile`](provider_session/CLI_MANAGE_provider_session_reconcile.md)

## `report`

- [`search`](report/CLI_MANAGE_report_search.md)
- [`return`](report/CLI_MANAGE_report_return.md)
- [`create`](report/CLI_MANAGE_report_create.md)

## `rules`

- [`search`](rules/CLI_MANAGE_rules_search.md)
- [`return`](rules/CLI_MANAGE_rules_return.md)
- [`hash`](rules/CLI_MANAGE_rules_hash.md)
- [`create`](rules/CLI_MANAGE_rules_create.md)
- [`edit`](rules/CLI_MANAGE_rules_edit.md)
- [`sync`](rules/CLI_MANAGE_rules_sync.md)

## `runtime`

- [`start`](runtime/CLI_MANAGE_runtime_start.md)
- [`stop`](runtime/CLI_MANAGE_runtime_stop.md)
- [`reconcile`](runtime/CLI_MANAGE_runtime_reconcile.md)

## `skills`

- [`search`](skills/CLI_MANAGE_skills_search.md)
- [`register`](skills/CLI_MANAGE_skills_register.md)
- [`rebuild`](skills/CLI_MANAGE_skills_rebuild.md)
- [`reconcile`](skills/CLI_MANAGE_skills_reconcile.md)

## `vector`

- [`search`](vector/CLI_MANAGE_vector_search.md)
- [`rebuild`](vector/CLI_MANAGE_vector_rebuild.md)
- [`activate`](vector/CLI_MANAGE_vector_activate.md)
- [`reconcile`](vector/CLI_MANAGE_vector_reconcile.md)
- [`prune`](vector/CLI_MANAGE_vector_prune.md)

## `workflow`

- [`search`](workflow/CLI_MANAGE_workflow_search.md)
- [`return`](workflow/CLI_MANAGE_workflow_return.md)
- [`register`](workflow/CLI_MANAGE_workflow_register.md)
- [`reconcile`](workflow/CLI_MANAGE_workflow_reconcile.md)
