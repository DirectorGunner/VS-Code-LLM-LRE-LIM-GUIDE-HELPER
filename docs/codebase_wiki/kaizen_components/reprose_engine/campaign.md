# `kaizen_components/reprose_engine/campaign`

[Up: `kaizen_components/reprose_engine`](../reprose_engine.md) · [Codebase wiki](../../CODEBASE_WIKI.md)

Campaign definition, packet preparation, submission verification, and integration.

## Files

- `__init__.py`: Campaign definition, packet preparation, submission verification, and integration.
- `campaign_commands.py`: Parse the direct prepare, verify, integrate, reprocess, purge, status and conformance commands and project their output.
- `campaign_language.py`: Human campaign CLI spellings over canonical command and argument identities.
- `completion_catalog.py`: Validate the completion records of a campaign's finished author tasks, and project the campaign's status.
- `configuration.py`: Load and authenticate one campaign, its manifest, and every path it declares.
- `configuration_files.py`: Campaign configuration files and folders: the pipeline error, JSON and hash reads, canonical bytes, the working and report roots, containment and plain file checks, configured file and directory resolution, and the shown form of a location and of a file error.
- `message_display.py`: Canonical campaign exceptions with deferred, source-owned human display metadata.
- `preflight.py`: Scan a manifest for files the packet preflight refuses, without spending a model call.
- `reprocessing.py`: Return one finished, set-aside or skipped file to ready, keeping its previous result as an event.
- `reprocessing_text.py`: Replaceable wording for completion reprocessing help and refusals.
- `span_selection.py`: Resolve the verification policy and the narrative spans one file requires a rewrite for.
- `submission.py`: Prepare a packet, verify one exact patch submission, and finish a verified rewrite's task.

## Command areas whose handler reaches this folder

- [`kaizen.py manage engines`](../../../CLI/MANAGE/engines/CLI_MANAGE_engines.md)
- [`kaizen.py manage gui`](../../../CLI/MANAGE/gui/CLI_MANAGE_gui.md)

## Calls into other folders, as caller and callee pairs

- [`kaizen_components`](../../kaizen_components.md): 68
- [`kaizen_components/reprose_engine`](../reprose_engine.md): 18
- [`kaizen_components/reprose_engine/classification`](classification.md): 18
- [`kaizen_components/savmi/catalogue`](../savmi/catalogue.md): 13
- [`kaizen_components/reprose_engine/database`](database.md): 9
- [`kaizen_components/reprose_engine/verification`](verification.md): 5
- [`kaizen_components/reprose_engine/markdown`](markdown.md): 3
- [`kaizen_components/reprose_engine/conformance`](conformance.md): 2
- [`kaizen_components/reprose_engine/analysis`](analysis.md): 1

## Calls from other folders, as caller and callee pairs

- [`tests/reprose`](../../tests/reprose.md): 80
- [`kaizen_components/reprose_engine/analysis`](analysis.md): 43
- [`tests/records`](../../tests/records.md): 33
- [`kaizen_components/reprose_engine/classification`](classification.md): 17
- [`kaizen_components/reprose_engine/coordination`](coordination.md): 12
- [`kaizen_components/reprose_engine`](../reprose_engine.md): 9
- [`kaizen_components/manage`](../manage.md): 7
- [`kaizen_components/reprose_engine/controllers`](controllers.md): 6
- [`kaizen_components/reprose_engine/monitor`](monitor.md): 4
- [`kaizen_components/reprose_engine/runners`](runners.md): 4
- [`kaizen_components/reprose_engine/conformance`](conformance.md): 2
- [`tests`](../../tests.md): 2
- [`kaizen_components/reprose_engine/verification`](verification.md): 1
