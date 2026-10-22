# kaizen.py manage rules create

Read the [area workflow and shared prerequisites](CLI_MANAGE_rules.md) before using this command.

Saves one rule's exact authored content as a draft for review through Scope, or with --apply publishes approved item and document revisions. Use when adding a rule to a rules document.

Usage: `kaizen.py manage rules create [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--repository` | flag | folder holding the doctrine sources to work on; defaults to the selected project's Kaizen folder, which is $KAIZEN for Kaizen; machine scope uses $KAIZEN, the current Kaizen installation |
| `--scope` | flag | project (default) or machine; machine applies only to rules. Accepted values: project \| machine. |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `--apply` | flag | publish the exact approved selection described by application |
| `request_id` | required field | stable nonblank request ID; changed inputs require a new ID |
| `target` | optional field | draft target: item; edit also accepts number, order or move. Accepted values: item. |
| `item` | optional field | create: exact body, optional term, metadata and placement; edit: entity_id, expected_revision_id and changed fields |
| `path` | optional field | destination path relative to the selected repository; on rules sync with request_id alone, a configured source path whose current exact spans are recorded as drafts chained to each item's head without modifying the file |
| `document` | optional field | complete versioned destination document metadata, including document_id, kind, edit_ownership and coverage; load_when is optional for a project document, and omission excludes its progressive disclosure list line |
| `application` | optional field | exact items, documents, expected_heads and authorization, with optional deletions; each authorization is qa_id plus content_hash, and each deletion is the entity_id and expected_revision_id of a published item the documents no longer list |

Required combinations:
1. Save a draft: request_id, target=item, item, path and document.
2. Publish with --apply: request_id and application. Draft fields are not accepted.

Example: `kaizen.py manage rules create --input_json request.json --output_json`
