# `kaizen_components/reprose_engine/controllers`

[Up: `kaizen_components/reprose_engine`](../reprose_engine.md) · [Codebase wiki](../../CODEBASE_WIKI.md)

Cooperative reprose controllers: harness identity, and the join-or-start controller loop.

## Files

- `__init__.py`: Cooperative reprose controllers: harness identity, and the join-or-start controller loop.
- `cleanup_failures.py`: Preserve cleanup interrupts while attaching every later teardown finding.
- `controller_decisions.py`: Bound supervisory context, at admission and for a review of a batch of file results, and accept only an explicit decision: continue or pause, the guidance addenda every later author call carries, and the files of the batch to retire.
- `controller_transports.py`: Execute structured supervisory calls using the existing contained provider transports.
- `controller_workspace.py`: Own one controller-call scratch directory through provider and file cleanup.
- `cooperative_loop.py`: Work one campaign shard as one controller over the campaign database.
- `cooperative_loop_steps.py`: The steps of a cooperative campaign join: the join state with its record output, the heartbeat ticker that renews the controller's row and its workers' task leases, reads stop requests and checks for tool drift, and the supervision and failed-run stops, plus the controller stop, the run summary and the timestamp they share.
- `harness_identity.py`: Detect which supported harness is driving this process, and mint its controller identity.
- `launcher.py`: Start several detached cooperative controllers on one campaign from a single command.
- `launcher_binding.py`: Bind a detached launch root to its actual controller across Windows redirectors.
- `launcher_console.py`: Select stable presentation for the launcher's authenticated private console protocol.
- `launcher_diagnostics.py`: Opt-in display recipes for canonical launcher diagnostics.
- `launcher_history.py`: Bounded, strict reads of the evidence a launch leaves behind: its controller consoles.
- `launcher_interrupted.py`: Settle an incomplete launch that never crossed its flushed startup boundary.
- `launcher_job.py`: Named Windows jobs retain detached controller containment across launcher exit.
- `launcher_process.py`: Pre-owned subprocess construction with interruption-deferred worker joining.
- `launcher_reconciliation.py`: Reconciliation of retained launcher journals: terminal records, receipts, retirement, and the admission check that proves every retained launch absent, or adopted by the controller rows its processes joined, before a new one starts.
- `launcher_recovery.py`: Atomic launcher lifecycle journals and proof-based admission recovery.
- `launcher_refusal.py`: Recover launch-owned evidence that a child refused before entering campaign work.
- `launcher_rollback.py`: Rollback of partially started detached controllers: the started controller record and its rollback error, exact root stops and reaps on Windows and POSIX, and the rollback of every started row.
- `launcher_transaction.py`: Commit-before-work admission and recovery of kernel-owned Windows launch jobs.
- `provider_controller.py`: Keep one AI supervisor for a controller lifetime: an admission decision before the first claim, then reviews of batches of file results, each an explicitly contextualized ephemeral call recorded as a call row.
- `stop_control.py`: Gracefully drain every controller of one campaign shard through stop requests on their database rows, with the process-table, identity and tree helpers the identity-safe stop builds on.
- `stop_now.py`: Identity-safely stop every controller of one campaign shard, proving each process tree absent before its row ends and whatever its workers held returns to ready.
- `stop_quiescence.py`: Identity-pin and quiesce a Windows process tree before emergency termination.
- `succession.py`: Run one cooperative controller through an ordered set of Reprose campaigns.
- `succession_command.py`: Validate command paths and run the managed Reprose succession supervisor.

## Command areas whose handler reaches this folder

- [`kaizen.py manage engines`](../../../CLI/MANAGE/engines/CLI_MANAGE_engines.md)

## Calls into other folders, as caller and callee pairs

- [`kaizen_components`](../../kaizen_components.md): 168
- [`kaizen_components/reprose_engine`](../reprose_engine.md): 28
- [`kaizen_components/reprose_engine/database`](database.md): 18
- [`kaizen_components/reprose_engine/monitor`](monitor.md): 9
- [`kaizen_components/reprose_engine/runners`](runners.md): 9
- [`kaizen_components/reprose_engine/campaign`](campaign.md): 6
- [`kaizen_components/orchestration`](../orchestration.md): 1
- [`kaizen_components/savmi/catalogue`](../savmi/catalogue.md): 1

## Calls from other folders, as caller and callee pairs

- [`tests/reprose`](../../tests/reprose.md): 159
- [`tests/records`](../../tests/records.md): 57
- [`kaizen_components/manage`](../manage.md): 10
- [`kaizen_components/reprose_engine/monitor`](monitor.md): 2
- [`tests`](../../tests.md): 2
- [`kaizen_components/reprose_engine/classification`](classification.md): 1
- [`kaizen_components/reprose_engine/conformance`](conformance.md): 1
- [`kaizen_components/savmi`](../savmi.md): 1
