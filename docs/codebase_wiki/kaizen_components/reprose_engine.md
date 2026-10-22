# `kaizen_components/reprose_engine`

[Up: `kaizen_components`](../kaizen_components.md) · [Codebase wiki](../CODEBASE_WIKI.md)

Reprose engine: reprose and conform documentation for use by inference models.

## Folders

- [`kaizen_components/reprose_engine/analysis`](reprose_engine/analysis.md): Evidence tooling: retained rejections, verifier replay, and campaign controller reports.
- [`kaizen_components/reprose_engine/campaign`](reprose_engine/campaign.md): Campaign definition, packet preparation, submission verification, and integration.
- [`kaizen_components/reprose_engine/classification`](reprose_engine/classification.md): Source-bound content templates and deterministic ownership evidence.
- [`kaizen_components/reprose_engine/conformance`](reprose_engine/conformance.md): Conformance process of reprose campaigns: organize documentation into a skill whose folder and file names say what each file holds, one complete subject per file within the line limit, with nothing added inside a file.
- [`kaizen_components/reprose_engine/controllers`](reprose_engine/controllers.md): Cooperative reprose controllers: harness identity, and the join-or-start controller loop.
- [`kaizen_components/reprose_engine/coordination`](reprose_engine/coordination.md): Continuous scheduling over the campaign database: workers that each claim one task at a time, the runner protocol and its cleanup, and patch validation.
- [`kaizen_components/reprose_engine/database`](reprose_engine/database.md): The campaign database: the work state every controller and worker of a reprose campaign shares.
- [`kaizen_components/reprose_engine/languages`](reprose_engine/languages.md): Language text owned by kaizen_components/reprose_engine.
- [`kaizen_components/reprose_engine/markdown`](reprose_engine/markdown.md): Source-owned Markdown parsing, span selection, and byte-exact rendering.
- [`kaizen_components/reprose_engine/monitor`](reprose_engine/monitor.md): Watch one campaign's progress and drive its runner through the neutral JSONL protocol.
- [`kaizen_components/reprose_engine/runners`](reprose_engine/runners.md): Runner processes that speak the reprose runner protocol for each supported harness.
- [`kaizen_components/reprose_engine/verification`](reprose_engine/verification.md): Deterministic fidelity verification of one candidate rewrite against pristine source.

## Files

- `__init__.py`: Reprose engine: reprose and conform documentation for use by inference models.
- `authoring.py`: Load the parameters an authoring runtime needs to produce an acceptable patch set.
- `campaign_authority.py`: Serialize replacement of a campaign's configuration: repinning and content template activation.
- `campaign_init.py`: Initialize a reprose campaign from a Markdown source tree.
- `campaign_layout.py`: The two folders of a reprose campaign and the one ID that names both.
- `campaign_root.py`: Resolve the one campaign root every coordination path hangs from.
- `default_policy.json`
- `discovery_roots.py`: Read the declared list of directories that hold reprose subjects and campaign roots.
- `file_lock.py`: Cross-platform reentrant byte-range lock for cooperating local processes.
- `provider_executable.py`: Select an installed Claude CLI without depending on a long-lived shell's PATH.
- `serialization.py`: Produce the exact bytes a completion record can be pinned to, and publish them without a torn read.
- `settings.py`: Validate Reprose configuration and resolve explicit runner overrides from one read.
- `subject_marker.py`: The file that marks a Markdown source tree as something a campaign can be run against.
- `tool_identity.py`: Digest the engine packages a completion record is bound to.

## Command areas whose handler reaches this folder

- [`kaizen.py manage engines`](../../CLI/MANAGE/engines/CLI_MANAGE_engines.md)
- [`kaizen.py manage gui`](../../CLI/MANAGE/gui/CLI_MANAGE_gui.md)

## Calls into other folders, as caller and callee pairs

- [`kaizen_components`](../kaizen_components.md): 676
- [`kaizen_components/savmi/catalogue`](savmi/catalogue.md): 15
- [`kaizen_components/orchestration`](orchestration.md): 2

## Calls from other folders, as caller and callee pairs

- [`tests/reprose`](../tests/reprose.md): 1553
- [`tests/records`](../tests/records.md): 175
- [`kaizen_components/manage`](manage.md): 54
- [`tests`](../tests.md): 4
- [`kaizen_components/savmi`](savmi.md): 1
