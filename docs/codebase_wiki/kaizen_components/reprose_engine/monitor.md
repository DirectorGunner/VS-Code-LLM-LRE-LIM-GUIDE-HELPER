# `kaizen_components/reprose_engine/monitor`

[Up: `kaizen_components/reprose_engine`](../reprose_engine.md) · [Codebase wiki](../../CODEBASE_WIKI.md)

Watch one campaign's progress and drive its runner through the neutral JSONL protocol.

## Files

- `__init__.py`: Watch one campaign's progress and drive its runner through the neutral JSONL protocol.
- `campaign_controller.py`: Drive one controller's workers over a campaign shard through the campaign database.
- `campaign_controller_actions.py`: The actions of the Reprose controller: runner validation, launch pausing and resumption, draining, stopping, waiting and the closed state.
- `campaign_controller_events.py`: The event side of the Reprose controller: scheduler events, call activity, the snapshot and the heartbeat.
- `campaign_controller_shared.py`: The members the ReproseController parts share, declared once so a type checker can follow them from part to part.
- `campaign_discovery.py`: Discover bounded, read-only campaign and subject candidates for the monitor.
- `campaign_discovery_records.py`: The records of campaign and subject discovery.
- `contained_io.py`: Bind a binary read to the exact file identity checked before it was opened.
- `controller_bounds.py`: Fixed protocol identifiers, the interpreter, and the hard limits every controller part is held to.
- `controller_files.py`: Controller helpers the monitor and the controller share: second-resolution stamps, canonical JSON, whether a controller row's process still runs, and the runner command.
- `controller_guard_support.py`: Shared identity and fail-closed cleanup support for held directory guards.
- `controller_publication_guard.py`: Hold directory chains against path replacement during guarded I/O.
- `controller_results.py`: Normalize scheduler endings into bounded, truthful controller results, statuses and stop reasons.
- `controller_runs.py`: Run one continuous scheduler run, or a single-file run, to a terminal controller state.
- `controller_supervision.py`: Admit a controller through its AI supervisor before the first claim, then review its file results in batches on the supervisor's own thread.
- `group_progress.py`: Watch a campaign's shard roots as one, reading the campaign database rather than driving them.
- `launcher_text.py`: Replaceable help for direct runner invocation and bounded campaign runs.
- `monitor_action_worker.py`: Run GUI discovery and command actions on dedicated owned worker threads.
- `monitor_actions.py`: Campaign selection, validation, and control actions shared by the monitor window.
- `monitor_cleanup.py`: Qt-independent ownership for retryable Reprose monitor cleanup.
- `monitor_command_state.py`: Retain and serialize GUI command ownership independently from campaign actions.
- `monitor_commands.py`: Parse the progress monitor command and choose headless, single-run, or window mode.
- `monitor_exit.py`: Bound shutdown of the standalone monitor process, including blocked Python threads.
- `monitor_observer.py`: Coalesce campaign observations on one owned worker so the Qt thread stays responsive.
- `monitor_outcome_records.py`: The display row, the presentation limits and the record and text helpers behind the Reprose monitor's outcome rows.
- `monitor_outcomes.py`: Project a campaign's bounded file results and controller ends for the Reprose monitor.
- `monitor_painting.py`: Refresh and paint a Reprose monitor window without owning its widget layout.
- `monitor_projection.py`: Convert Reprose snapshots into a bounded, toolkit-neutral monitor presentation.
- `monitor_projection_rows.py`: The rows of the monitor presentation: the monitor text, the view dataclasses, display state and status kinds, control availability, claim, completion and event rows, diagnostics, controller activity and the AI status.
- `monitor_shutdown.py`: Bounded worker and controller shutdown for the Reprose monitor window.
- `monitor_spans.py`: Show the span progress of the work in flight, kept apart from controller occupancy.
- `monitor_styles.py`: Turn one colour palette into the window stylesheet, without importing a GUI toolkit.
- `monitor_text.py`: Bound untrusted text before presenting it on monitor GUI surfaces.
- `monitor_theme.py`: Colour palettes the progress window offers, resolved without importing a GUI toolkit.
- `monitor_view.py`: Lazily enter the PySide6 Reprose progress window.
- `monitor_widgets.py`: Small PySide6 widget helpers used only after the GUI entry point is invoked.
- `monitor_window.py`: PySide6 progress window for one Reprose campaign or read-only campaign group.
- `monitor_window_shared.py`: The members the ProgressWindow parts share, declared once so a type checker can follow them from part to part.
- `progress_models.py`: Immutable data models shared by Reprose progress readers and presenters.
- `progress_reader.py`: Read one campaign's standing from the campaign database into a single bounded progress snapshot.
- `progress_summaries.py`: Summaries of a campaign's standing in the campaign database for the progress reader: UTC stamps, bounded health warnings, task counts, finished files, activity lines, outcome records and the merged controller view.
- `runner_launch.py`: Complete recognized built-in runner commands without shell wrappers or settings writes.
- `runner_task_state.py`: Track one submitted monitor-runner task's immutable identity and progress.
- `runner_transport.py`: Bounded subprocess transport for one external runner speaking the JSONL protocol.
- `runner_transport_control.py`: The control side of the bounded runner transport: cancelling a task, waiting for its terminal event, the captured diagnostics and the proven close.
- `runner_transport_shared.py`: The members the RunnerClient parts share, declared once so a type checker can follow them from part to part.
- `supervision_policy.py`: The supervisor's policy facts and the application of its decisions.
- `windows_directory_io.py`: Read Windows directory entries through already-open directory handles.
- `windows_directory_open.py`: Open, scan and close Windows directory entries through already-open directory handles: child directories, created child directories, child files, the bounded name scan and the handle close.

## Command areas whose handler reaches this folder

- [`kaizen.py manage engines`](../../../CLI/MANAGE/engines/CLI_MANAGE_engines.md)

## Calls into other folders, as caller and callee pairs

- [`kaizen_components`](../../kaizen_components.md): 134
- [`kaizen_components/reprose_engine`](../reprose_engine.md): 31
- [`kaizen_components/reprose_engine/database`](database.md): 17
- [`kaizen_components/reprose_engine/coordination`](coordination.md): 7
- [`kaizen_components/reprose_engine/campaign`](campaign.md): 4
- [`kaizen_components/reprose_engine/conformance`](conformance.md): 2
- [`kaizen_components/reprose_engine/controllers`](controllers.md): 2

## Calls from other folders, as caller and callee pairs

- [`tests/reprose`](../../tests/reprose.md): 117
- [`kaizen_components/reprose_engine/runners`](runners.md): 44
- [`tests/records`](../../tests/records.md): 19
- [`kaizen_components/reprose_engine/controllers`](controllers.md): 9
- [`kaizen_components/reprose_engine/coordination`](coordination.md): 4
- [`kaizen_components/reprose_engine/analysis`](analysis.md): 3
- [`kaizen_components/reprose_engine`](../reprose_engine.md): 2
- [`kaizen_components/reprose_engine/conformance`](conformance.md): 2
- [`kaizen_components/reprose_engine/classification`](classification.md): 1
