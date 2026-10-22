# kaizen.py manage rules sync

Read the [area workflow and shared prerequisites](CLI_MANAGE_rules.md) before using this command.

Preserves a supplied rules file and drafts each of its items separately for review through Scope, or with --apply rebuilds the documents from approved items. Use when a rules document was edited outside the CLI or is imported for the first time.

Marked design HTML uses an approved document application.

Usage: `kaizen.py manage rules sync [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--repository` | flag | folder holding the doctrine sources to work on; defaults to the selected project's Kaizen folder, which is $KAIZEN for Kaizen; machine scope uses $KAIZEN, the current Kaizen installation |
| `--scope` | flag | project (default) or machine; machine applies only to rules. Accepted values: project \| machine. |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `--apply` | flag | publish the exact approved selection described by application |
| `request_id` | required field | stable nonblank request ID; changed inputs require a new ID |
| `source_path` | optional field | supplied file path; original bytes and individual item locations are preserved before drafting |
| `path` | optional field | destination path relative to the selected repository; on rules sync with request_id alone, a configured source path whose current exact spans are recorded as drafts chained to each item's head without modifying the file |
| `document` | optional field | complete versioned destination document metadata, including document_id, kind, edit_ownership and coverage; load_when is optional for a project document, and omission excludes its progressive disclosure list line |
| `first_order` | optional field | first destination item position, default 1 |
| `application` | optional field | exact items, documents, expected_heads and authorization, with optional deletions; each authorization is qa_id plus content_hash, and each deletion is the entity_id and expected_revision_id of a published item the documents no longer list |
| `published_snapshot` | optional field | true for explicit first-install import of this noun's published source files; verifies hashes and records unknown ancestry/review truthfully |
| `preserve_stored_instructions` | optional field | rules machine sync only: preserve stored operating instructions, histories, mirrors and effective protected paths without conversion or retirement |
| `convert_archive_id` | optional field | rules machine sync only: prepare separate unpublished candidates and explicit dispositions from a verified instruction archive |
| `migrate_sources` | optional field | project sync: explicit path, expected_sha256 and versioned metadata declarations; preserve raw originals and prepare individual drafts without publication |

Required combinations:
1. Draft supplied Markdown items: request_id, source_path, path and document; first_order is optional (default 1).
2. Record the existing published corpus: request_id and published_snapshot=true, without --apply.
3. Prepare project source conversion: request_id and migrate_sources, without --apply.
4. Publish approved items with --apply: request_id and application.
5. Apply design HTML: --apply with request_id, source_path and application.
6. Preserve machine instruction evidence: --scope machine with request_id and preserve_stored_instructions=true, without --apply.
7. Draft preserved machine instructions: --scope machine with request_id and convert_archive_id, without --apply.
8. Record a configured source's current spans as drafts chained to each item's head: request_id and path alone, without --apply.

Example: `kaizen.py manage rules sync --input_json request.json --output_json`
