# kaizen.py manage rules hash

Read the [area workflow and shared prerequisites](CLI_MANAGE_rules.md) before using this command.

Checks the authored, revision, lineage and published-file hashes of rules without writing; with --apply, runs an approved application or the recovery and repair modes. Use when a rules document may have drifted from its published revisions.

--apply requires an exact approved application, or request_id plus recovery resume or restore. Draft writes calculate hashes automatically.

Usage: `kaizen.py manage rules hash [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--repository` | flag | folder holding the doctrine sources to work on; defaults to the selected project's Kaizen folder, which is $KAIZEN for Kaizen; machine scope uses $KAIZEN, the current Kaizen installation |
| `--scope` | flag | project (default) or machine; machine applies only to rules. Accepted values: project \| machine. |
| `--state` | flag | published (default), draft, or history; exact revision IDs can select historical content. Accepted values: published \| draft \| history. |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `--apply` | flag | execute an approved application or the documented recovery/repair mode |
| `request_id` | required field | stable nonblank request ID; changed inputs require a new ID |
| `application` | optional field | exact items, documents, expected_heads and authorization, with optional deletions; each authorization is qa_id plus content_hash, and each deletion is the entity_id and expected_revision_id of a published item the documents no longer list |
| `recovery` | optional field | hash --apply only: resume or restore the publication named by request_id. Accepted values: resume \| restore. |
| `repair` | optional field | hash --apply: list of document_id, exact published revision_id and observed_sha256; restores published bytes and archives observed edits |

Required combinations:
1. Check: omit --input_json and --apply; selectors choose the source and state.
2. Publish with --apply: request_id and application.
3. Recover with --apply: request_id and recovery=resume/restore.
4. Restore published bytes with --apply: request_id and repair.
Application, recovery and repair are separate payload modes.

Example: `kaizen.py manage rules hash --output_json`
