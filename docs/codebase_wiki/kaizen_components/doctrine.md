# `kaizen_components/doctrine`

[Up: `kaizen_components`](../kaizen_components.md) · [Codebase wiki](../CODEBASE_WIKI.md)

Rules, definitions, exact source publication and machine-specific instructions.

## Folders

- [`kaizen_components/doctrine/languages`](doctrine/languages.md): Language text owned by kaizen_components/doctrine.

## Files

- `__init__.py`: Rules, definitions, exact source publication and machine-specific instructions.
- `application_authorization.py`: Consume exact item and container selections recorded by existing owner Scope answers.
- `application_selection.py`: Pin exact revisions, approved document inputs and current file/head baselines.
- `authored_hashes.py`: Exact authored UTF-8 hashes and versioned, deterministic revision envelopes.
- `authoring_context.py`: Validate the destination and current ownership for individual draft operations.
- `authoring_schema.py`: Managed exact item history, independent heads and published document membership.
- `bootstrap_maintenance.py`: Route instruction maintenance and readiness through completed portable publications.
- `bootstrap_schema.py`: Synced BOOTSTRAP.md generations and their sections, immutable once written; renders read the newest.
- `bootstrap_sync.py`: Sync docs/BOOTSTRAP.md as one immutable generation of template sections.
- `bootstrap_template.py`: Read the BOOTSTRAP.md template into ordered sections that each name the outputs they render into.
- `darwin_identity.py`: Read macOS host and installation-volume UUIDs without creating local identity state.
- `definition_itemizer.py`: Definition itemization: the canonical definition entries of the definition documents, their identity rules, and the reference graph they form.
- `design_sync.py`: Retain exact supplied HTML before its Scope-authorized design operation executes.
- `disclosure_render.py`: Render each instruction file from the synced template sections that target it, the progressive disclosure list of the published documents it lists and the critical doctrine items it carries.
- `discovery.py`: Discover marked doctrine and design references within the bounded source roots.
- `document_hashes.py`: Hash every authored document under ``docs/`` so an unrequested edit is one changed column.
- `document_metadata.py`: Read versioned document declarations from Markdown blocks and HTML comments.
- `document_operations.py`: Prepare exact document operations for Scope authorization and managed publication.
- `draft_schema.py`: Durable non-reused identity allocation and immutable individual draft receipts.
- `exact_packets.py`: Lossless published item framing with explicit UTF-8 byte lengths and stable anchors.
- `import_origin.py`: Keep source predecessor claims separate from the available local revision chain.
- `import_schema.py`: Immutable source provenance for revisions admitted without their originating database.
- `instruction_candidates.py`: Prepare individual unpublished machine rules from verified preserved instructions.
- `instruction_preservation.py`: Capture operating-instruction rows, revisions and mirrors without changing their behavior.
- `instruction_retirement.py`: Retire captured instruction storage only after exact rule-backed replacements exist.
- `instruction_transition.py`: Keep captured protected-folder behavior available until managed storage retirement.
- `item_authoring.py`: Typed rule/definition creation and field-preserving edits from exact revisions.
- `item_comparison.py`: Advisory sequence comparisons retain exact spans and visible authored differences.
- `item_drafts.py`: Typed individual draft writes; publication heads and source files never change here.
- `item_integrity.py`: Independent authored, envelope, lineage and output integrity findings; never rehash.
- `item_layout.py`: Atomic item placement revisions preserve identities, authored bytes and references.
- `item_metadata.py`: Typed authored item fields and derived structural assignment checks.
- `item_overlap.py`: Advisory exact authored copies and definition namespace collisions.
- `item_parsing.py`: Item primitives shared by the rule itemization and the definition itemization.
- `item_queries.py`: Literal bounded search and exact revision return over explicit publication states.
- `item_references.py`: Resolve explicit item identities against selected published heads without number inference.
- `item_store.py`: Exact revision readback and transactional permanent identity allocation.
- `item_sync.py`: Archive complete supplied files and save individually valid exact drafts.
- `itemizer.py`: Read source projections and historical drift evidence for exact item migration.
- `machine_identity.py`: Machine identity: SHA-256 of the OS install id, never hostname.
- `machine_rule_runtime.py`: Load the installed machine's published guidance for local sessions and protection snapshots.
- `machine_rule_selection.py`: Select published machine guidance and typed protection without interpreting prose.
- `machine_rule_sources.py`: Read installation-local machine instructions and report identity mismatches without writes.
- `markdown_records.py`: Extract bounded Markdown rule/definition packets, identities, and visible prose.
- `portable_discovery.py`: Read marked documents under configured roots without repository-specific inventory.
- `portable_metadata.py`: Validate repository-independent source ownership and disclosure declarations.
- `preserved_document.py`: Admit an unchanged human-owned structural source without a model write path.
- `publication_archive.py`: Journal-captured publication bytes and disposable per-request promotion staging beneath the project data root's runtime folder.
- `publication_commit.py`: Record verified document snapshots and advance exact approved item heads atomically.
- `publication_cutover.py`: Journal a mixed source publication with an exact template transition.
- `publication_engine.py`: CLI-owned journaled publication: prepare, stage, promote, verify and recover.
- `publication_journal.py`: Transaction-local publication journaling; no source, approval or head mutations.
- `publication_maintenance.py`: Restore exact published files or refresh disclosure through the publication journal.
- `publication_schema.py`: Immutable publication requests and append-only recovery progress.
- `publication_template.py`: Prepare, guard and commit an exactly authorized template within a publication journal.
- `published_generation.py`: Read exact completed publication generations without mixing current drafts or history.
- `published_import.py`: Admit exact portable source snapshots with truthful imported provenance and no file writes.
- `reference_schema.py`: Immutable reference edges bind permanent identities and optional exact historical revisions.
- `rule_itemizer.py`: Rule itemization: Markdown packets, applied setup entries, and framework rules.
- `schema.py`: Authored rule/definition state and retained immutable projection history.
- `source_archive_schema.py`: Immutable private source archives remain retrievable after active source retirement.
- `source_archives.py`: Immutable exact source payloads accessed only through managed record interfaces.
- `source_attributes.py`: Per-source Git transport attributes preserve authored bytes through checkout.
- `source_configuration.py`: Doctrine sources, fixed in code and checked against the selected root: Kaizen's namespace, source roots, exclusions, numbering grammar and framework adapter, and for every other project one namespace whose sources are its docs/.
- `source_migration.py`: Preserve raw sources and prepare item drafts and container candidates without publication.
- `source_migration_read.py`: Read current source bytes and preserve their exact item spans for explicit migration.
- `source_migration_render.py`: Render candidate packet framing without rewriting source-authored item bodies.
- `source_ownership.py`: Enforce current source ownership and expected bytes at the common promotion boundary.
- `source_sync.py`: Record a configured source's current exact spans as drafts chained to each entity's head, without writing the file.
- `structural_sources.py`: Optional exact-span readers for configured framework paragraphs and setup list items.
- `sync_packets.py`: Read independent sync candidates while retaining exact original UTF-8 byte spans.
- `sync_schema.py`: Immutable supplied-file bytes and per-item sync outcomes.
- `vocabulary.py`: Closed doctrine vocabularies and category canonicalization.

## Command areas whose handler reaches this folder

- [`kaizen.py adapt annotation`](../../CLI/ADAPT/annotation/CLI_ADAPT_annotation.md)
- [`kaizen.py adapt blocker`](../../CLI/ADAPT/blocker/CLI_ADAPT_blocker.md)
- [`kaizen.py adapt goal`](../../CLI/ADAPT/goal/CLI_ADAPT_goal.md)
- [`kaizen.py adapt plan`](../../CLI/ADAPT/plan/CLI_ADAPT_plan.md)
- [`kaizen.py adapt program`](../../CLI/ADAPT/program/CLI_ADAPT_program.md)
- [`kaizen.py adapt research`](../../CLI/ADAPT/research/CLI_ADAPT_research.md)
- [`kaizen.py adapt task`](../../CLI/ADAPT/task/CLI_ADAPT_task.md)
- [`kaizen.py improve annotation`](../../CLI/IMPROVE/annotation/CLI_IMPROVE_annotation.md)
- [`kaizen.py improve blocker_eval`](../../CLI/IMPROVE/blocker_eval/CLI_IMPROVE_blocker_eval.md)
- [`kaizen.py improve lab`](../../CLI/IMPROVE/lab/CLI_IMPROVE_lab.md)
- [`kaizen.py improve retrospective`](../../CLI/IMPROVE/retrospective/CLI_IMPROVE_retrospective.md)
- [`kaizen.py manage annotation`](../../CLI/MANAGE/annotation/CLI_MANAGE_annotation.md)
- [`kaizen.py manage bootstrap`](../../CLI/MANAGE/bootstrap/CLI_MANAGE_bootstrap.md)
- [`kaizen.py manage database`](../../CLI/MANAGE/database/CLI_MANAGE_database.md)
- [`kaizen.py manage definitions`](../../CLI/MANAGE/definitions/CLI_MANAGE_definitions.md)
- [`kaizen.py manage harness`](../../CLI/MANAGE/harness/CLI_MANAGE_harness.md)
- [`kaizen.py manage intake`](../../CLI/MANAGE/intake/CLI_MANAGE_intake.md)
- [`kaizen.py manage projects`](../../CLI/MANAGE/projects/CLI_MANAGE_projects.md)
- [`kaizen.py manage provider_session`](../../CLI/MANAGE/provider_session/CLI_MANAGE_provider_session.md)
- [`kaizen.py manage rules`](../../CLI/MANAGE/rules/CLI_MANAGE_rules.md)
- [`kaizen.py scope annotation`](../../CLI/SCOPE/annotation/CLI_SCOPE_annotation.md)
- [`kaizen.py scope answer`](../../CLI/SCOPE/answer/CLI_SCOPE_answer.md)
- [`kaizen.py scope goal`](../../CLI/SCOPE/goal/CLI_SCOPE_goal.md)
- [`kaizen.py scope plan`](../../CLI/SCOPE/plan/CLI_SCOPE_plan.md)
- [`kaizen.py scope program`](../../CLI/SCOPE/program/CLI_SCOPE_program.md)
- [`kaizen.py scope question`](../../CLI/SCOPE/question/CLI_SCOPE_question.md)
- [`kaizen.py scope research`](../../CLI/SCOPE/research/CLI_SCOPE_research.md)
- [`kaizen.py scope task`](../../CLI/SCOPE/task/CLI_SCOPE_task.md)
- [`kaizen.py verify annotation`](../../CLI/VERIFY/annotation/CLI_VERIFY_annotation.md)

## Calls into other folders, as caller and callee pairs

- [`kaizen_components`](../kaizen_components.md): 231
- [`kaizen_components/database_lifecycle`](database_lifecycle.md): 48
- [`kaizen_components/orchestration/policy_snapshots`](orchestration/policy_snapshots.md): 2
- [`kaizen_components/scope`](scope.md): 1

## Calls from other folders, as caller and callee pairs

- [`tests/records`](../tests/records.md): 368
- [`tests`](../tests.md): 147
- [`kaizen_components/manage`](manage.md): 40
- [`kaizen_components`](../kaizen_components.md): 1
- [`kaizen_components/orchestration/policy_snapshots`](orchestration/policy_snapshots.md): 1
- [`kaizen_components/orchestration/supervision`](orchestration/supervision.md): 1
- [`kaizen_components/session_import`](session_import.md): 1
