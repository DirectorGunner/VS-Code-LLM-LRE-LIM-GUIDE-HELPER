# `kaizen_components/orchestration`

[Up: `kaizen_components`](../kaizen_components.md) · [Codebase wiki](../CODEBASE_WIKI.md)

Orchestration control plane for governed sessions, vendor adapters, approvals, tools, and the supervisor daemon.

## Folders

- [`kaizen_components/orchestration/adapters`](orchestration/adapters.md): Explicit engine-adapter registry and the frozen turn contract.
- [`kaizen_components/orchestration/approval_lifecycle`](orchestration/approval_lifecycle.md): Static ApprovalBroker mixins.
- [`kaizen_components/orchestration/artifact_cache_store`](orchestration/artifact_cache_store.md): Static ArtifactCache mixins.
- [`kaizen_components/orchestration/diff_snapshot_lifecycle`](orchestration/diff_snapshot_lifecycle.md): Static DiffSnapshotManager mixins.
- [`kaizen_components/orchestration/dispatch_voting`](orchestration/dispatch_voting.md): Static implementation modules for dispatch.
- [`kaizen_components/orchestration/history_queries`](orchestration/history_queries.md): Static implementation modules for history_service.
- [`kaizen_components/orchestration/languages`](orchestration/languages.md): Language text owned by kaizen_components/orchestration.
- [`kaizen_components/orchestration/loopback_transport`](orchestration/loopback_transport.md): Static implementation modules for loopback.
- [`kaizen_components/orchestration/parsers`](orchestration/parsers.md): Pure parsers for externally recorded model-session artifacts.
- [`kaizen_components/orchestration/policy_snapshots`](orchestration/policy_snapshots.md): Static implementation modules for policy.
- [`kaizen_components/orchestration/proposal_execution`](orchestration/proposal_execution.md): Static WorkspaceProposalExecutor mixins.
- [`kaizen_components/orchestration/session_read_model`](orchestration/session_read_model.md): Static implementation modules for session_reads.
- [`kaizen_components/orchestration/session_turn_execution`](orchestration/session_turn_execution.md): Static implementation modules for session_drive.
- [`kaizen_components/orchestration/supervision`](orchestration/supervision.md): Static mixins for the public Supervisor facade.
- [`kaizen_components/orchestration/tool_gateway_operations`](orchestration/tool_gateway_operations.md): Static ToolGateway mixins.
- [`kaizen_components/orchestration/workflow_contract_runtime`](orchestration/workflow_contract_runtime.md): Static implementation modules for workflow_contract.
- [`kaizen_components/orchestration/workspace_path_io`](orchestration/workspace_path_io.md): Static WorkspacePathAuthority mixins.
- [`kaizen_components/orchestration/writer_lease_lifecycle`](orchestration/writer_lease_lifecycle.md): Static WorkspaceWriterLease mixins.

## Files

- `__init__.py`: Orchestration control plane for governed sessions, vendor adapters, approvals, tools, and the supervisor daemon.
- `apply_evidence.py`: Normalize bounded, content-free evidence for approved workspace application outcomes.
- `approvals.py`: Public ApprovalBroker facade with ordinary static mixin inheritance.
- `approvals_shared.py`: The members the ApprovalBroker parts share, declared once so a type checker can follow them from part to part.
- `approvals_support.py`: Daemon-owned durable approval broker.
- `artifact_cache.py`: Immutable artifacts beneath the project data root's runtime folder, with bounded retention metadata.
- `artifact_cache_shared.py`: The members the ArtifactCache parts share, declared once so a type checker can follow them from part to part.
- `artifact_cache_support.py`: Shared declarations for the immutable artifact cache beneath the project data root's runtime folder.
- `capability_display.py`: Preserve canonical capability values while carrying explicitly fresh human wording.
- `child_environment.py`: The one child-environment builder.
- `children.py`: Child process ownership and env composition.
- `connection_service.py`: Stable public capability projection for normal extension connections.
- `continuation.py`: Exact bounded transcript continuation for daemon-rehydrated conversations.
- `control_presentation.py`: Present explicitly requested human control responses without changing canonical clients.
- `daemon_cli.py`: ``kaizen.py daemon`` subcommand.
- `daemon_language.py`: Public daemon syntax and presentation over unchanged canonical wire identities.
- `diff_snapshot_support.py`: Shared declarations for immutable approval-time diff snapshots.
- `diff_snapshots.py`: Immutable approval-time file snapshots and exact pre/post-apply verification.
- `diff_snapshots_shared.py`: The members the DiffSnapshotManager parts share, declared once so a type checker can follow them from part to part.
- `dispatch.py`: Fan-out write-scope scheduler.
- `dispatch_support.py`: Fan-out write-scope scheduler.
- `engine.py`: On-demand engine lifecycle: keepalive refcount, linger, and the parent-watch exit rule.
- `git_state.py`: Bounded Git provenance probe for record handlers that must remain process-pure.
- `governed_mode.py`: Plan-owned task attachment for the ``session/govern`` loopback operation.
- `history_service.py`: Session-list projection facade.
- `history_service_support.py`: Shared vocabulary for the session/list projection.
- `local_runtime_pointer.py`: Engine-side authority for the DEVROOT-local installed-runtime active pointer.
- `loopback.py`: Loopback control channel for the supervisor daemon.
- `loopback_support.py`: Loopback control channel for the supervisor daemon.
- `model_io_protocol.py`: Bounded in-memory chunk and ACK primitives for plaintext model-I/O boundaries.
- `modes.py`: Distribution and session mode seams.
- `policy.py`: Default-deny policy chokepoint.
- `policy_snapshot_validation.py`: Bounded per-conversation policy-snapshot validation.
- `policy_support.py`: Default-deny policy chokepoint.
- `proposal_executor.py`: Provider-neutral, whole-request workspace proposal application.
- `proposal_executor_shared.py`: The members the WorkspaceProposalExecutor parts share, declared once so a type checker can follow them from part to part.
- `proposal_executor_support.py`: Shared declarations for provider-neutral workspace proposal application.
- `provider_io_protocol.py`: Strict provider-visible capture event envelopes.
- `session_artifacts.py`: Pre-record attachment/context materialization and bounded prompt composition.
- `session_drive.py`: Driven-conversation lifecycle and approval rendezvous.
- `session_drive_support.py`: Driven-conversation lifecycle and approval rendezvous.
- `session_reads.py`: The zero-process capability snapshot read that `kaizen.py capability-snapshot` serves.
- `session_reads_support.py`: Pure helpers and constants for the zero-process capability snapshot read.
- `session_receipts.py`: Durable request receipts for ``session/start`` and ``session/turn``.
- `supervisor.py`: Public supervisor facade backed by static implementation mixins.
- `supervisor_core.py`: Supervisor daemon runtime.
- `supervisor_shared.py`: The members the Supervisor parts share, declared once so a type checker can follow them from part to part.
- `supervisor_shared_state.py`: The data members the Supervisor parts share, declared once so a type checker can follow them from part to part.
- `tool_gateway.py`: Public ToolGateway facade with ordinary static mixins.
- `tool_gateway_shared.py`: The members the ToolGateway parts share, declared once so a type checker can follow them from part to part.
- `tool_gateway_support.py`: Provider-neutral, workspace-bounded tools for driven model clients.
- `workflow_contract.py`: Workflow input, capability, probe, and immutable relaunch contracts.
- `workflow_contract_support.py`: Workflow input, capability, probe, and immutable relaunch contracts.
- `workflow_history.py`: Bounded in-process workflow journal.
- `workflow_observation.py`: Bounded read-only Claude transcript scanning and observational Workflow projection.
- `workflow_occurrence.py`: Owned Workflow occurrence state machine and idempotent Stop projection.
- `workflow_projection.py`: Strict workflow projection codecs and pure external-history folding.
- `workflow_service.py`: Compatibility facade for bounded Workflow contracts, state, and observations.
- `workspace_path_authority.py`: Public WorkspacePathAuthority facade with static mixins.
- `workspace_path_authority_shared.py`: The members the WorkspacePathAuthority parts share, declared once so a type checker can follow them from part to part.
- `workspace_path_support.py`: Handle-anchored authority for bounded workspace file operations.
- `writer_lease.py`: Atomic ownership registry and the daemon's single workspace-writer lease.
- `writer_lease_shared.py`: The members the WorkspaceWriterLease parts share, declared once so a type checker can follow them from part to part.
- `writer_lease_support.py`: Atomic owned-run registry updates and the daemon's single workspace-writer lease.

## Command areas whose handler reaches this folder

- [`kaizen.py adapt learning`](../../CLI/ADAPT/learning/CLI_ADAPT_learning.md)
- [`kaizen.py manage database`](../../CLI/MANAGE/database/CLI_MANAGE_database.md)
- [`kaizen.py manage engines`](../../CLI/MANAGE/engines/CLI_MANAGE_engines.md)
- [`kaizen.py manage fleet`](../../CLI/MANAGE/fleet/CLI_MANAGE_fleet.md)
- [`kaizen.py manage graph`](../../CLI/MANAGE/graph/CLI_MANAGE_graph.md)
- [`kaizen.py manage vector`](../../CLI/MANAGE/vector/CLI_MANAGE_vector.md)
- [`kaizen.py verify audit`](../../CLI/VERIFY/audit/CLI_VERIFY_audit.md)
- [`kaizen.py verify database`](../../CLI/VERIFY/database/CLI_VERIFY_database.md)

## Calls into other folders, as caller and callee pairs

- [`kaizen_components`](../kaizen_components.md): 388
- [`kaizen_components/database_lifecycle`](database_lifecycle.md): 55
- [`kaizen_components/fleet`](fleet.md): 28
- [`kaizen_components/savmi/catalogue`](savmi/catalogue.md): 20
- [`kaizen_components/session_record_store`](session_record_store.md): 16
- [`kaizen_components/fleet/coordination_leases`](fleet/coordination_leases.md): 8
- [`kaizen_components/backends`](backends.md): 3
- [`kaizen_components/doctrine`](doctrine.md): 2
- [`kaizen_components/schemas`](schemas.md): 2
- [`kaizen_components/manage`](manage.md): 1

## Calls from other folders, as caller and callee pairs

- [`tests/records`](../tests/records.md): 65
- [`tests`](../tests.md): 18
- [`kaizen_components`](../kaizen_components.md): 9
- [`kaizen_components/fleet`](fleet.md): 6
- [`kaizen_components/session_record_store`](session_record_store.md): 3
- [`kaizen_components/db_recovery`](db_recovery.md): 2
- [`kaizen_components/doctrine`](doctrine.md): 2
- [`kaizen_components/graph/knowledge`](graph/knowledge.md): 2
- [`kaizen_components/reprose_engine/controllers`](reprose_engine/controllers.md): 1
- [`kaizen_components/reprose_engine/runners`](reprose_engine/runners.md): 1
- [`kaizen_components/verify`](verify.md): 1
- [`tests/knowledge_graph`](../tests/knowledge_graph.md): 1
- [`tests/reprose`](../tests/reprose.md): 1
