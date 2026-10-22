# kaizen.py manage definitions return

Read the [area workflow and shared prerequisites](CLI_MANAGE_definitions.md) before using this command.

Returns one saved definition revision's exact text, hashes, lineage and metadata, by entity, revision or display id, or a document's published revision with --document_id. Use when the exact authored text of a definition is needed, such as before editing it.

Use --id with an entity, revision or document-qualified display ID; --state draft or history selects unpublished or historical revisions. --document_id alone returns that document's published revision: path, metadata, framing, file_sha256 and ordered members.

Usage: `kaizen.py manage definitions return [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--repository` | flag | folder holding the doctrine sources to work on; defaults to the selected project's Kaizen folder, which is $KAIZEN for Kaizen |
| `--scope` | flag | project (default); definitions use project scope. Accepted values: project. |
| `--id` | flag | ID of the record to read or change |
| `--document_id` | flag | qualify an item by permanent document identity; alone on return, select that published document |
| `--state` | flag | published (default), draft, or history; exact revision IDs can select historical content. Accepted values: published \| draft \| history. |

Example: `kaizen.py manage definitions return --id ENTITY_OR_REVISION_ID --output_json`
