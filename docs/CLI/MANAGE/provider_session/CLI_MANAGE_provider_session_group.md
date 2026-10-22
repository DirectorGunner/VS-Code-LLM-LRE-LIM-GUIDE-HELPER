# kaizen.py manage provider_session group

[Area index and available verbs](CLI_MANAGE_provider_session.md).

Previews, or with apply true writes in one transaction, a logical campaign session that groups already imported transcripts, restarts included, under one campaign as campaign-only evidence. Use when several transcripts belong to one campaign's run.

Usage: `kaizen.py manage provider_session group [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `campaign_path` | required field | absolute campaign path; restarts belong to the same campaign; no campaign files are read or changed |
| `title` | required field | display title for the logical campaign session |
| `evidence_ref` | required field | evidence identifying this campaign and its transcript membership |
| `members` | required field | array of objects with provider, native_session_id, verified_prefix_bytes, and verified_prefix_sha256; each names an already imported transcript and its verified prefix |
| `apply` | optional field | boolean; false or omitted previews without writes, true applies the group atomically |

Example: `kaizen.py manage provider_session group --input_json group.json --output_json`
