# `kaizen_components/reprose_engine/runners`

[Up: `kaizen_components/reprose_engine`](../reprose_engine.md) · [Codebase wiki](../../CODEBASE_WIKI.md)

Runner processes that speak the reprose runner protocol for each supported harness.

## Files

- `__init__.py`: Runner processes that speak the reprose runner protocol for each supported harness.
- `authoring_contract.py`: The authoring contract, the reply schema, and the local checks both authoring modes share.
- `claude_runner.py`: Drive Claude sessions through the Reprose JSONL runner protocol.
- `claude_runner_service.py`: The service side of the Claude runner: the protocol name, whole-event emission, the usage counters the engine stores, and the handling of one assigned task and of every request that arrives on stdin.
- `codex_answer.py`: Read one bounded Codex final answer through identity-bound file evidence.
- `codex_call_io.py`: Hold exact Codex call files through execution, evidence retention, and cleanup.
- `codex_cleanup_report.py`: Recover or report retained private Codex runtime cleanup ownership.
- `codex_file_handles.py`: Own Windows call files and deletion handles without path-based replacement gaps.
- `codex_launch_lease.py`: Hold and revalidate the complete private Codex runtime during one provider call.
- `codex_runner.py`: Speak the reprose runner protocol, driving Codex CLI sessions from one worker.
- `codex_runner_shared.py`: The members the CodexRunner parts share, declared once so a type checker can follow them from part to part.
- `codex_runtime.py`: Own, create, quarantine, and remove one private Codex runtime.
- `codex_windows_cleanup.py`: Remove an identity-bound Windows subtree and prove parent-relative absence.
- `file_assessment.py`: Check complete file candidates against the same source authority as acceptance.
- `provider_artifacts.py`: Retain complete provider output when an authoring call cannot be consumed.
- `provider_ownership.py`: In-process ownership records for provider subprocess resources.
- `provider_process.py`: Owned provider-process launch, handoff, and proven cleanup.
- `provider_process_jobs.py`: Provider process ownership: the process and invocation errors, the owner registry, the Windows job objects every provider child runs under, and the owned resource, assignment and settlement helpers.
- `provider_resources.py`: Acquisition and cleanup boundaries for provider-owned operating-system resources.
- `provider_windows_spawn.py`: Windows provider creation with raw-handle ownership before Popen publication.
- `session_archive.py`: Atomically retain each provider invocation beneath its campaign without touching provider homes.
- `span_authoring.py`: Author one span per session call, banking each acceptance so restarts resume mid-document.
- `unit_authoring.py`: Author and bank complete template-selected units through either provider transport.
- `unit_requests.py`: Render catalog requests and keep response and repair scope aligned with whole units.

## Command areas whose handler reaches this folder

- [`kaizen.py manage engines`](../../../CLI/MANAGE/engines/CLI_MANAGE_engines.md)

## Calls into other folders, as caller and callee pairs

- [`kaizen_components`](../../kaizen_components.md): 49
- [`kaizen_components/reprose_engine/monitor`](monitor.md): 44
- [`kaizen_components/reprose_engine`](../reprose_engine.md): 13
- [`kaizen_components/reprose_engine/classification`](classification.md): 5
- [`kaizen_components/reprose_engine/campaign`](campaign.md): 4
- [`kaizen_components/reprose_engine/coordination`](coordination.md): 2
- [`kaizen_components/reprose_engine/verification`](verification.md): 2
- [`kaizen_components/orchestration`](../orchestration.md): 1
- [`kaizen_components/reprose_engine/analysis`](analysis.md): 1

## Calls from other folders, as caller and callee pairs

- [`tests/reprose`](../../tests/reprose.md): 69
- [`kaizen_components/reprose_engine/controllers`](controllers.md): 9
- [`kaizen_components/reprose_engine/coordination`](coordination.md): 2
- [`kaizen_components/reprose_engine`](../reprose_engine.md): 1
- [`kaizen_components/reprose_engine/conformance`](conformance.md): 1
