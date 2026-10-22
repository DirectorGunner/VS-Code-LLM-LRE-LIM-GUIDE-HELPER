# kaizen.py manage definitions edit

Read the [area workflow and shared prerequisites](CLI_MANAGE_definitions.md) before using this command.

Saves a field-preserving revision of a definition, or a number, order or move mapping, as a draft for review through Scope, or with --apply publishes the approved selection. Use when a published definition's wording, number or position must change.

Item changes require entity_id and expected_revision_id. --apply takes request_id and application; document edits are approved Scope operations.

Usage: `kaizen.py manage definitions edit [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--repository` | flag | folder holding the doctrine sources to work on; defaults to the selected project's Kaizen folder, which is $KAIZEN for Kaizen |
| `--scope` | flag | project (default); definitions use project scope. Accepted values: project. |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `--apply` | flag | publish the exact approved selection described by application |
| `request_id` | required field | stable nonblank request ID; changed inputs require a new ID |
| `target` | optional field | draft target: item; edit also accepts number, order or move. Accepted values: item \| number \| order \| move. |
| `item` | optional field | create: exact body, optional term, metadata and placement; edit: entity_id, expected_revision_id and changed fields |
| `path` | optional field | destination path relative to the selected repository; on rules sync with request_id alone, a configured source path whose current exact spans are recorded as drafts chained to each item's head without modifying the file |
| `document` | optional field | complete versioned destination document metadata, including document_id, kind, edit_ownership and coverage; load_when is optional for a project document, and omission excludes its progressive disclosure list line |
| `assignments` | optional field | complete placement changes: entity_id, expected_revision_id and display_id/order/document_id for the target |
| `documents` | optional field | layout destinations keyed by document_id, each containing path and metadata |
| `application` | optional field | exact items, documents, expected_heads and authorization, with optional deletions; each authorization is qa_id plus content_hash, and each deletion is the entity_id and expected_revision_id of a published item the documents no longer list |

Required combinations:
1. Edit an item: request_id, target=item, item, path and document. Item requires entity_id, expected_revision_id and the fields to change. Omitted authored fields are retained.
2. Change numbering, order or location: request_id, target=number/order/move, assignments and documents.
3. Publish with --apply: request_id and application.

Example: `kaizen.py manage definitions edit --input_json request.json --output_json`
