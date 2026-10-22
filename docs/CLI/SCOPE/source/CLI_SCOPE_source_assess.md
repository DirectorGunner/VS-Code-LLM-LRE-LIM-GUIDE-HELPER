# kaizen.py scope source assess

[Area index and available verbs](CLI_SCOPE_source.md).

Records an assessment of a source: where it lives, the version or commit assessed, its license, retrieval time and content hash, and why it is authoritative for the work, optionally superseding an earlier assessment. Use when research relies on an external source and its authority must be recorded.

Usage: `kaizen.py scope source assess [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `source_id` | required field | the source's own identifier, stable across assessments |
| `authority_tier` | required field | where the source sits in the evidence precedence: a standard or specification, official documentation, a maintained implementation, or design guidance. Accepted values: normative \| official_docs \| implementation \| design_guidance. |
| `url_or_repository` | required field | where the source lives |
| `summary` | required field | why the source is authoritative for the work |
| `version_or_commit` | optional field | the version or commit assessed |
| `retrieved_at` | optional field | when the source was retrieved |
| `content_hash` | optional field | sha256 of the retrieved bytes |
| `license` | optional field | the source's license |
| `supersedes` | optional field | the source id this assessment supersedes |
| `body` | optional field | assessment notes |

Example: `kaizen.py scope source assess --input_json request.json --output_json`
