# kaizen.py manage definitions search

Read the [area workflow and shared prerequisites](CLI_MANAGE_definitions.md) before using this command.

Finds published definitions by keyword, phrase, id, file or category, or drafts and history with --state. Use when looking up what a term means in this project or locating a definition to change.

Use --case_sensitive for exact letter case. Results are bounded navigation; `manage definitions return` retrieves exact text.

Usage: `kaizen.py manage definitions search [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--repository` | flag | folder holding the doctrine sources to work on; defaults to the selected project's Kaizen folder, which is $KAIZEN for Kaizen |
| `--scope` | flag | project (default); definitions use project scope. Accepted values: project. |
| `--query` | flag | literal keyword or phrase; case-insensitive by default; omit to list eligible items up to the limit |
| `--id` | flag | ID of the record to read or change |
| `--document_id` | flag | qualify an item by permanent document identity; alone on return, select that published document |
| `--file` | flag | filter search by the stored repository-relative document path |
| `--category` | flag | filter search by an exact category name, case-insensitively |
| `--state` | flag | published (default), draft, or history; exact revision IDs can select historical content. Accepted values: published \| draft \| history. |
| `--case_sensitive` | flag | match the keyword or literal phrase with its authored letter case; default is insensitive |
| `--similar_to` | flag | report advisory exact/near-copy matches to one selected entity or revision; no semantic verdict |
| `--limit` | flag | maximum matching items; default 20, accepted range 1 through 100 |

Example: `kaizen.py manage definitions search --query "topic" --output_json`
