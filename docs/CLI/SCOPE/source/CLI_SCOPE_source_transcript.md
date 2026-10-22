# kaizen.py scope source transcript

[Area index and available verbs](CLI_SCOPE_source.md).

Pulls a YouTube video's English caption tracks into generation/transcriptor/YT_transcripts/<channel>/<title>_<video-id>/; `manage intake stage` then preserves their units. Use when research needs a video's spoken content as a source.

Usage: `kaizen.py scope source transcript [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `-yt` | flag | YouTube video id or watch URL; its English caption tracks land under generation/transcriptor/YT_transcripts/<channel>/<title>_<video-id>/ |

Example: `kaizen.py scope source transcript -yt <video-id-or-url> --output_json`
