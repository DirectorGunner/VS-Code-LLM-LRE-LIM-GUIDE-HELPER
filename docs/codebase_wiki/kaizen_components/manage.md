# `kaizen_components/manage`

[Up: `kaizen_components`](../kaizen_components.md) · [Codebase wiki](../CODEBASE_WIKI.md)

No package docstring says what this folder is for.

## Folders

- [`kaizen_components/manage/languages`](manage/languages.md)

## Files

- `__init__.py`
- `annotation_records.py`: Manage annotation records.
- `command_doc.py`: The rendered command reference, the page tree under docs/CLI/, from the leaf contract and the catalogue.
- `configuration_service.py`: The manage configuration area: `sync` records what configuration.toml holds as one generation, `prune` deletes every generation but the newest with its settings, `search` lists the generations, and `return` reads one generation or one key's history. configuration.toml stays what every consumer reads; nothing here serves a value.
- `content_store_records.py`: Typed content-store catalog: the Control DB as sole catalog and governance authority.
- `engine_launch_service.py`: Resolve, preview, and launch Reprose controllers with explicit provider selection.
- `engine_service.py`: MANAGE engine: create, rename, delete, discover, recover, run, and stop reprose campaigns.
- `engine_templates.py`: Template diagnostics and reviewed catalog activation for the Reprose CLI.
- `evidence_history.py`: Read retained evidence without assigning domain ownership or changing historical bytes.
- `fleet_service.py`: The `manage fleet` area: register this node, read the roster, and reconcile after isolation.
- `gotcha_permission.py`: The owner's permission gate on a GOTCHA write.
- `gotcha_purge.py`: Delete GOTCHA records by id, with their revisions and the session attachments to those revisions.
- `gotcha_records.py`: Manage gotcha records.
- `graph_service.py`: The six `manage graph` verbs over one selected project.
- `gui_service.py`: MANAGE gui: open one named window as a detached child and return the terminal at once.
- `harness_registry.py`: Durable harness registry: the control surfaces able to own a conversation loop.
- `harness_status.py`: The harness status that `manage harness status` serves: doctrine drift, broken language texts, and what is waiting.
- `inputs.py`: Manage family CLI input contracts.
- `intake_operations.py`: Prepared structured intake, immutable external effect and atomic catalog finalization.
- `intake_records.py`: Manage intake records.
- `language_inventory.py`: Discover language directories and inspect data without executing discovered code.
- `language_map.py`: Render the language inventory and publish one map with a guarded replacement.
- `languages_service.py`: Dispatch explicit language-map generation, one map per language with a pack, with localized typed failures.
- `project_initialize.py`: manage projects initialize: make, repair, or rebind the selected project's Kaizen folder (specification sections 2.3 to 2.6, rulings 7, 11, 12, 13, 22 and 23).
- `record_purge.py`: Owner-gated ordinary-record purge: plan, confirm, apply.
- `record_purge_apply.py`: Validate a saved purge plan against the current one and delete the selected rows.
- `record_purge_planning.py`: Resolve purge targets, close them over the declared references, order the deletes, and assemble the plan.
- `record_purge_tables.py`: Purge plan constants, table metadata, and the row helpers that planning and applying a record purge share.
- `reference_service.py`: Dispatch generated-reference checks and writes to their declared domain owner.
- `report_service.py`: Create, search and return generated inventory, periodic and topic reports.
- `reports.py`: Build the generated reports `manage report create` writes.
- `rule_context.py`: Resolve the selected repository's doctrine sources or the installation's private rule scope.
- `rule_surface.py`: The shared six-verb public rule and definition command shape.
- `rules_service.py`: Six verbs for individual rule/definition drafts and exact approved publication.
- `schema_doc.py`: The rendered schema document, docs/DB_SCHEMA_KAIZEN.md, from the control-database declarations.
- `service.py`: MANAGE family services: preservation, retrieval, reconciliation, observation, and infrastructure lifecycle bound to the existing operator surfaces.
- `skill_dispatch.py`: Skill-management dispatch for the `manage skills` verbs, and the plan confirmation every skill mutation needs.
- `surface.py`: Manage family: nouns, verbs, admitted arguments, and leaf metadata.
- `translation_drift.py`: Compare one language's translated documents with the sha256 pins its SOURCES.json records.
- `vector_commands.py`: Code-vector lifecycle and semantic-search command surface.
- `wiki_service.py`: `manage graph wiki`: the codebase wiki of the selected checkout's registered graph, checked or regenerated under docs/codebase_wiki/ of the project's data root (graph/knowledge/wiki.py).
- `work_allocation_prune.py`: Remove recorded work allocations that no plan holds and whose folders hold no file.
- `workflow_service.py`: The `manage workflow` area: register a graph, read the runs it produced, and reconcile it.

## Command areas whose handler reaches this folder

- [`kaizen.py adapt source`](../../CLI/ADAPT/source/CLI_ADAPT_source.md)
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
- [`kaizen.py verify skill`](../../CLI/VERIFY/skill/CLI_VERIFY_skill.md)
- [`kaizen.py verify source`](../../CLI/VERIFY/source/CLI_VERIFY_source.md)

## Calls into other folders, as caller and callee pairs

- [`kaizen_components`](../kaizen_components.md): 372
- [`kaizen_components/savmi`](savmi.md): 82
- [`kaizen_components/database_lifecycle`](database_lifecycle.md): 68
- [`kaizen_components/savmi/catalogue`](savmi/catalogue.md): 56
- [`kaizen_components/doctrine`](doctrine.md): 40
- [`kaizen_components/graph/knowledge`](graph/knowledge.md): 31
- [`kaizen_components/reprose_engine`](reprose_engine.md): 19
- [`kaizen_components/reprose_engine/controllers`](reprose_engine/controllers.md): 10
- [`kaizen_components/code_vectors`](code_vectors.md): 9
- [`kaizen_components/reprose_engine/classification`](reprose_engine/classification.md): 8
- [`kaizen_components/reprose_engine/database`](reprose_engine/database.md): 8
- [`kaizen_components/skill_management`](skill_management.md): 8
- [`kaizen_components/reprose_engine/campaign`](reprose_engine/campaign.md): 7
- [`kaizen_components/comfyui_workflows`](comfyui_workflows.md): 6
- [`kaizen_components/session_import`](session_import.md): 5
- [`kaizen_components/db_recovery`](db_recovery.md): 3
- [`kaizen_components/fleet`](fleet.md): 3
- [`kaizen_components/session_record_store`](session_record_store.md): 3
- [`kaizen_components/design_specs`](design_specs.md): 2
- [`kaizen_components/reprose_engine/markdown`](reprose_engine/markdown.md): 1
- [`kaizen_components/reprose_engine/verification`](reprose_engine/verification.md): 1
- [`kaizen_components/skill_context_management`](skill_context_management.md): 1

## Calls from other folders, as caller and callee pairs

- [`tests/records`](../tests/records.md): 225
- [`tests`](../tests.md): 12
- [`tests/knowledge_graph`](../tests/knowledge_graph.md): 12
- [`tests/reprose`](../tests/reprose.md): 12
- [`kaizen_components`](../kaizen_components.md): 2
- [`tests/benchmarks/graph/knowledge`](../tests/benchmarks/graph/knowledge.md): 2
- [`kaizen_components/database_lifecycle`](database_lifecycle.md): 1
- [`kaizen_components/orchestration/supervision`](orchestration/supervision.md): 1
- [`kaizen_components/skill_context_management`](skill_context_management.md): 1
