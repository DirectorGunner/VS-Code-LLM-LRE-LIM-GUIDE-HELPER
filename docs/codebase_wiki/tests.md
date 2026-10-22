# `tests`

[Codebase wiki](CODEBASE_WIKI.md)

No package docstring says what this folder is for.

## Folders

- [`tests/benchmarks`](tests/benchmarks.md)
- [`tests/database_explorer`](tests/database_explorer.md)
- [`tests/knowledge_graph`](tests/knowledge_graph.md)
- [`tests/records`](tests/records.md)
- [`tests/reprose`](tests/reprose.md)
- [`tests/vscode_ext`](tests/vscode_ext.md)

## Files

- `lane_manifest.py`: Lane ownership for tests/run_tests.py: every test module and the lane that runs it.
- `lane_probe.py`: Report the progress of the test runs under the work folder while they last, for a monitor to show.
- `project_fixture.py`: Scratch Kaizen and DEVROOT roots for the project tests, which run the real kaizen.py as a child process.
- `run_tests.py`: Run the test lanes: allocate one run root under work/, run the selection in a child unittest process confined to it, and remove the root.
- `test_audit_bindings.py`: Python binding and family import checks parse source without executing the audited module.
- `test_audit_data_folders.py`: Kaizen's data folders are left out of the code audit by where they lie, never by their name.
- `test_authored_hashes.py`: Independent byte checks for authored bodies and revision identity coverage.
- `test_bootstrap_template.py`: The template reader splits sections at level-two headings, reads each section's output targets, keeps every authored byte except the marker lines, and denies a malformed template naming the line.
- `test_configuration_overlay.py`: A project's configuration.toml in its Kaizen folder over Kaizen's: the one reader in process with the roots patched to scratch folders, and commands through the real kaizen.py as a child process over scratch roots (tests/project_fixture.py).
- `test_database_scope_reads.py`: Explicit installation reads remain query-only and cannot drift into a project database.
- `test_disclosure_render.py`: Each instruction file renders from the synced sections that target it, the progressive disclosure list of the project documents whose targets include it, and the critical items whose critical list names it, grouped under their document's title; the baseline outputs differ only in their targeted sections, documents and items.
- `test_doctrine_documents.py`: Metadata discovery and complete, portable source projections without a database.
- `test_doctrine_markdown.py`: Packet grammar, normalized approval prose, and definition semantics.
- `test_document_operations.py`: Exact document inputs yield discoverable containers without document draft records.
- `test_exact_packets.py`: Golden UTF-8 packet boundaries and independent revision integrity checks.
- `test_framework_rules.py`: Focused checks for the framework-rule ingestion: the rule sentence that opens each of the six numbered sections of KAIZEN_SYSTEM.md becomes KS-0..KS-5, a section count other than six or a section that opens with a block instead of a sentence answers the typed denial, and the framework document on disk parses.
- `test_gui_leaves.py`: Focused checks for the gui leaves: manage gui explorer --database parses and dispatches to the explorer window's registry entry with the spawn patched so no window opens, manage gui monitor --reprose still reaches the reprose monitor, manage gui monitor --model parses and dispatches to the model monitor window, the reprose monitor logs beneath the project runtime folder and the other windows beneath the engine-wide one, the answer and the startup refusal show the log and a campaign root tool-root-relative and never absolutely, an explorer call without its flag is refused as no interface flag, a campaign root beside --model is refused as an argument conflict naming --reprose before anything is resolved or launched, a flag the other verb owns or a campaign root on the explorer is refused as undeclared before any dispatch, and the leaf contract carries the flags, effect, and example the document renders.
- `test_item_comparison.py`: Near-copy findings preserve negation, numeric, URL, code and scope differences.
- `test_item_references.py`: Number reuse, historical pins and definition cycles retain exact target identities.
- `test_lane_manifest.py`: Complete lane selection, early refusal, the repository-root guard, the child's progress record (tests.unittest_progress) and the probe that reports it (tests.lane_probe), using source reads, in-memory inputs and temporary directories standing in for the repository root, the run root and the work folder.
- `test_machine_identity.py`: Installation identity boundaries, native buffer validation and digest-only exposure.
- `test_machine_rule_selection.py`: Machine text is local-only; write restrictions come solely from explicit metadata.
- `test_machine_rule_sources.py`: Machine sources remain installation-local, private and unchanged on mismatches.
- `test_model_availability.py`: Focused checks for runtime and model selection: every lane's runtime key admits exactly the four runtime ids and refuses a fifth naming the field, the vector lanes refuse the served runtimes naming transformers, the reviewer refuses transformers naming the served runtimes, each resolver answers for its runtime with no server running, the reviewer's advisories name the selected runtime, and the review contract hash separates runtimes.
- `test_path_display.py`: Path-bearing denials keep their repair information without exposing absolute roots.
- `test_path_roots.py`: Focused checks for the declared path roots: a payload or content path resolves under DEVROOT and the selected project's code folder and Kaizen folder, a declared model root admits a model asset and nothing else, a path outside every root answers the typed denial that shows the path tool-root-relative or by name and names each root by the variable that declares it, a missing model asset names the model root variables searched, a refused transcript source shows its path the same way, and the tool root stands in, named KAIZEN, when DEVROOT is undeclared.
- `test_portable_discovery.py`: Configured source roots and outputs in an unrelated repository fixture.
- `test_portable_metadata.py`: Portable metadata validation and inert HTML discovery.
- `test_preserved_document.py`: Human-source admission compares exact structural spans and has no source write effect.
- `test_project_check.py`: The per-command project check, run through the real kaizen.py as a child process over scratch roots (tests/project_fixture.py): a HEAD that moved within its history is accepted after one git start, a code folder that is no longer the project and a Kaizen folder missing a required folder are refused, and a renamed code folder renames its Kaizen folder unless a process works in that folder.
- `test_project_children.py`: Kaizen's children answer for their parent's project: each launch starts its child in the selected project's data root with the engine root first on its import path, read in process with the process starts captured, and one real module child started that way from a scratch Kaizen folder (tests/project_fixture.py).
- `test_project_head.py`: The HEAD reader in process over scratch git repositories: head reads HEAD and its ref from the .git folder without starting git, contains asks git for a commit, and record and recorded keep the commit a Kaizen folder last saw.
- `test_project_initialize.py`: manage projects initialize through the real kaizen.py as a child process over scratch roots (tests/project_fixture.py): it makes a project's Kaizen folder, repairs what is missing, binds a code folder the per-command check refuses, and writes nothing in the code folder.
- `test_project_registry.py`: The project registry and the host settings in process over scratch roots (tests/project_fixture.py): the registry writes the pointer table of a scratch control database and its export, and the host settings files of a scratch Kaizen folder are made once and follow a renamed code folder.
- `test_project_runtime.py`: External project runtime and machine fleet ownership over isolated fixture roots.
- `test_project_schema.py`: manage database schema --projects through the real kaizen.py as a child process over scratch roots (tests/project_fixture.py): run from the tool root it carries a regenerate or a check to every registered project, and run from a project it is refused.
- `test_project_selection.py`: Project selection from the working directory and the KAIZEN and DEVROOT variables: the real kaizen.py run as a child process over scratch roots (tests/project_fixture.py), and the selection's own reads in process.
- `test_pyrefly_check.py`: The Pyrefly check runs the real checker over scratch Python files and returns each error as a lint finding.
- `test_runtime_process_gate.py`: Exact-process discovery, no-network failure states, and platform observation contracts.
- `test_source_attributes.py`: Authored bytes survive isolated Git index checkouts under differing newline settings.
- `test_source_ownership.py`: Actual source replacements and removals cannot bypass current human ownership.
- `test_structural_sources.py`: Configured adapters retain exact original spans and independent edit ownership.
- `test_typescript_check.py`: The TypeScript check gives files under a configuration that matches none of them to the checked-script fallback.
- `test_vector_generation.py`: Production generation through an isolated typed shard with a deterministic fake embedder.
- `test_vector_profile_prune.py`: Focused checks for profile pruning: a retired profile's payload and status rows go and nothing else does, the active profile is refused, the reconcile leg honours the operator's switch and defers under a promotion in flight, and a rebuild's selection sees the pruned rows as missing.
- `test_vector_test_embeds.py`: Isolated test-embed storage, profile identity fencing, and production selection admission.
- `test_work_containment.py`: The allocated-work check: every write location outside an allocated work folder refuses before any write.
- `test_yt_transcript.py`: Focused URL, output-layout, containment, and artifact-transaction tests.
- `unittest_progress.py`: Run unittest as `python -m unittest` does, keep the run's progress in its run root for tests/lane_probe.py, and print the seconds each selected module took.
- `wsl-sandbox-test.ps1`

## Calls into other folders, as caller and callee pairs

- [`kaizen_components`](kaizen_components.md): 1179
- [`kaizen_components/savmi/catalogue`](kaizen_components/savmi/catalogue.md): 900
- [`kaizen_components/doctrine`](kaizen_components/doctrine.md): 515
- [`kaizen_components/reprose_engine/database`](kaizen_components/reprose_engine/database.md): 352
- [`kaizen_components/scope`](kaizen_components/scope.md): 278
- [`kaizen_components/manage`](kaizen_components/manage.md): 263
- [`kaizen_components/graph/knowledge`](kaizen_components/graph/knowledge.md): 251
- [`kaizen_components/savmi`](kaizen_components/savmi.md): 232
- [`kaizen_components/reprose_engine/controllers`](kaizen_components/reprose_engine/controllers.md): 218
- [`kaizen_components/reprose_engine/verification`](kaizen_components/reprose_engine/verification.md): 202
- [`kaizen_components/database_explorer`](kaizen_components/database_explorer.md): 188
- [`kaizen_components/adapt`](kaizen_components/adapt.md): 168
- [`kaizen_components/reprose_engine/conformance`](kaizen_components/reprose_engine/conformance.md): 159
- [`kaizen_components/reprose_engine/markdown`](kaizen_components/reprose_engine/markdown.md): 148
- [`kaizen_components/reprose_engine/monitor`](kaizen_components/reprose_engine/monitor.md): 136
- [`kaizen_components/reprose_engine`](kaizen_components/reprose_engine.md): 129
- [`kaizen_components/reprose_engine/campaign`](kaizen_components/reprose_engine/campaign.md): 115
- [`kaizen_components/reprose_engine/classification`](kaizen_components/reprose_engine/classification.md): 102
- [`kaizen_components/session_import`](kaizen_components/session_import.md): 92
- [`kaizen_components/verify`](kaizen_components/verify.md): 72
- [`kaizen_components/reprose_engine/runners`](kaizen_components/reprose_engine/runners.md): 69
- [`kaizen_components/design_specs`](kaizen_components/design_specs.md): 66
- [`kaizen_components/reprose_engine/coordination`](kaizen_components/reprose_engine/coordination.md): 61
- [`kaizen_components/code_vectors`](kaizen_components/code_vectors.md): 52
- [`kaizen_components/transcriptor`](kaizen_components/transcriptor.md): 49
- [`kaizen_components/verify/code_audit`](kaizen_components/verify/code_audit.md): 44
- [`kaizen_components/orchestration`](kaizen_components/orchestration.md): 41
- [`kaizen_components/reprose_engine/analysis`](kaizen_components/reprose_engine/analysis.md): 41
- [`kaizen_components/database_lifecycle`](kaizen_components/database_lifecycle.md): 38
- [`kaizen_components/orchestration/supervision`](kaizen_components/orchestration/supervision.md): 30
- [`kaizen_components/db_recovery`](kaizen_components/db_recovery.md): 26
- [`kaizen_components/skill_management`](kaizen_components/skill_management.md): 26
- [`kaizen_components/fleet`](kaizen_components/fleet.md): 24
- [`kaizen_components/improve`](kaizen_components/improve.md): 23
- [`kaizen_components/session_import/codex`](kaizen_components/session_import/codex.md): 15
- [`kaizen_components/backends`](kaizen_components/backends.md): 13
- [`kaizen_components/session_import/claude_code`](kaizen_components/session_import/claude_code.md): 13
- [`kaizen_components/schemas`](kaizen_components/schemas.md): 8
- [`kaizen_components/orchestration/policy_snapshots`](kaizen_components/orchestration/policy_snapshots.md): 7
- [`kaizen_components/skill_context_management`](kaizen_components/skill_context_management.md): 7
- [`kaizen_components/orchestration/adapters`](kaizen_components/orchestration/adapters.md): 4
- [`kaizen_components/orchestration/loopback_transport`](kaizen_components/orchestration/loopback_transport.md): 3
- [`kaizen_components/session_record_store`](kaizen_components/session_record_store.md): 3
- [`kaizen_components/comfyui_workflows`](kaizen_components/comfyui_workflows.md): 1
- [`kaizen_components/fleet/coordination_store`](kaizen_components/fleet/coordination_store.md): 1
