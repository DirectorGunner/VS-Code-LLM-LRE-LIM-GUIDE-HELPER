# kaizen.py manage provider_session register

[Area index and available verbs](CLI_MANAGE_provider_session.md).

Imports one Claude Code or Codex transcript file, the only way a transcript enters the records, optionally into an existing campaign group. Use when a provider session must be kept as evidence.

Usage: `kaizen.py manage provider_session register [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `source_path` | required field | absolute path of the transcript file to register |
| `provider` | required field | claude\|codex; the provider plane the transcript belongs to |
| `group_id` | optional field | existing logical campaign group to associate this transcript with |

Example: `kaizen.py manage provider_session register --input_json register.json --output_json`
