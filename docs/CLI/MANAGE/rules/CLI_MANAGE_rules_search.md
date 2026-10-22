# kaizen.py manage rules search

Read the [area workflow and shared prerequisites](CLI_MANAGE_rules.md) before using this command.

Finds published rules by keyword, phrase, id, file or category, or drafts and history with --state. Use when checking which rules govern a change or locating a rule to edit.

Use --case_sensitive for exact letter case. Results are bounded navigation; `manage rules return` retrieves exact text.

Usage: `kaizen.py manage rules search [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--repository` | flag | folder holding the doctrine sources to work on; defaults to the selected project's Kaizen folder, which is $KAIZEN for Kaizen; machine scope uses $KAIZEN, the current Kaizen installation |
| `--scope` | flag | project (default) or machine; machine applies only to rules. Accepted values: project \| machine. |
| `--query` | flag | literal keyword or phrase; case-insensitive by default; omit to list eligible items up to the limit |
| `--id` | flag | ID of the record to read or change |
| `--document_id` | flag | qualify an item by permanent document identity; alone on return, select that published document |
| `--file` | flag | filter search by the stored repository-relative document path |
| `--category` | flag | filter search by an exact category name, case-insensitively |
| `--state` | flag | published (default), draft, or history; exact revision IDs can select historical content. Accepted values: published \| draft \| history. |
| `--case_sensitive` | flag | match the keyword or literal phrase with its authored letter case; default is insensitive |
| `--similar_to` | flag | report advisory exact/near-copy matches to one selected entity or revision; no semantic verdict |
| `--limit` | flag | maximum matching items; default 20, accepted range 1 through 100 |

Example: `kaizen.py manage rules search --query "topic" --output_json`
