# `kaizen_components/transcriptor`

[Up: `kaizen_components`](../kaizen_components.md) · [Codebase wiki](../CODEBASE_WIKI.md)

YouTube transcript fetcher and its language text.

## Folders

- [`kaizen_components/transcriptor/languages`](transcriptor/languages.md): Language text owned by kaizen_components/transcriptor.

## Files

- `__init__.py`: YouTube transcript fetcher and its language text.
- `yt_transcript.py`: yt_transcript.py - pull YouTube-provided transcripts as timestamped JSON.
- `yt_transcript_paths.py`: Transcript output paths: the channel and video folder names, artifact names, staging and atomic commit.

## Command areas whose handler reaches this folder

- [`kaizen.py scope source`](../../CLI/SCOPE/source/CLI_SCOPE_source.md)

## Calls into other folders, as caller and callee pairs

- [`kaizen_components`](../kaizen_components.md): 47

## Calls from other folders, as caller and callee pairs

- [`tests`](../tests.md): 30
- [`tests/records`](../tests/records.md): 19
- [`kaizen_components/scope`](scope.md): 1
