# kaizen.py manage vector rebuild

[Area index and available verbs](CLI_MANAGE_vector.md).

Embeds the project's files as whole-file and source-chunk vectors into searchable payloads, optionally bounded by a path prefix or a file limit, resuming partial coverage. Use after code changes, when `manage vector search` reports missing or stale coverage.

Usage: `kaizen.py manage vector rebuild [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `--limit` | flag | optional positive file selection limit; omit for the full scope; equivalent to max_files, never supply both |
| `model_revision` | optional field | the embedding model revision; the configured one when omitted |
| `confirm_projection` | optional field | the projection confirmation the previous pass reported |
| `lease_token` | optional field | the build lease token the previous pass reported |
| `batch_size` | optional field | source chunks embedded per batch, from 1 to 64; 16 when omitted; whole files embed individually |
| `path` | optional field | a path prefix that bounds the pass |
| `max_files` | optional field | optional positive file selection limit; omit for the full scope; equivalent to --limit, never supply both |
| `workspace_root` | optional field | the workspace vectorized |
| `dev_root` | optional field | the folder holding the shared Python environment, inside DEVROOT; DEVROOT when omitted, and refused while DEVROOT is undeclared |

Example: `kaizen.py manage vector rebuild --input_json request.json --output_json`
