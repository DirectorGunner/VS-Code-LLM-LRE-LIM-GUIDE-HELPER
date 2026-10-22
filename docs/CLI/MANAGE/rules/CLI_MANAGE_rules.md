# kaizen.py manage rules

Manage rules and their source documents through individual drafts. Published revisions remain authoritative while proposed changes develop through Scope.

Open a verb page for its complete command reference.

| Verb | Purpose | Open |
| --- | --- | --- |
| `search` | Finds published rules by keyword, phrase, id, file or category, or drafts and history with --state. Use when checking which rules govern a change or locating a rule to edit. | [CLI_MANAGE_rules_search.md](CLI_MANAGE_rules_search.md) |
| `return` | Returns one saved rule revision's exact text, hashes, lineage and metadata, by entity, revision or display id, or a document's published revision with --document_id. Use when the exact text of a rule is needed, such as before editing or citing it. | [CLI_MANAGE_rules_return.md](CLI_MANAGE_rules_return.md) |
| `hash` | Checks the authored, revision, lineage and published-file hashes of rules without writing; with --apply, runs an approved application or the recovery and repair modes. Use when a rules document may have drifted from its published revisions. | [CLI_MANAGE_rules_hash.md](CLI_MANAGE_rules_hash.md) |
| `create` | Saves one rule's exact authored content as a draft for review through Scope, or with --apply publishes approved item and document revisions. Use when adding a rule to a rules document. | [CLI_MANAGE_rules_create.md](CLI_MANAGE_rules_create.md) |
| `edit` | Saves a field-preserving revision of a rule, or a number, order or move mapping, as a draft for review through Scope, or with --apply publishes the approved selection. Use when a published rule's wording, number or position must change. | [CLI_MANAGE_rules_edit.md](CLI_MANAGE_rules_edit.md) |
| `sync` | Preserves a supplied rules file and drafts each of its items separately for review through Scope, or with --apply rebuilds the documents from approved items. Use when a rules document was edited outside the CLI or is imported for the first time. | [CLI_MANAGE_rules_sync.md](CLI_MANAGE_rules_sync.md) |

### Item workflow

`kaizen.py` below uses the installed project's shared Python interpreter. Store structured requests in UTF-8 JSON files; JSON escapes such as `\r\n` decode into authored body bytes. Reuse a request ID only when retrying exactly the same inputs.

1. `kaizen.py manage rules search --query "exact phrase" --output_json` searches literal keywords or phrases without regard to letter case. Add `--case_sensitive` for authored case, or `--id` for a permanent entity/revision ID or a document-qualified display number. Use `--state draft` for pending work; published content is the default.
2. `kaizen.py manage rules create --input_json item.json --output_json` saves one item. The payload contains `target: "item"`, `request_id`, destination `path`, complete `document` metadata and `item`. The item contains exact `body`, `metadata` and `placement`; a definition also has its authored `term`. Placement supplies `document_id`, `display_id` and positive `order`.
3. `kaizen.py manage rules return --id revision_id --state draft --output_json` returns the saved authored text, metadata and hashes for the existing Scope exchange. An edit supplies `item.entity_id`, `item.expected_revision_id` and the changed fields to `edit`; omitted body/term/metadata fields retain their exact values.
4. `kaizen.py manage rules edit --apply --input_json application.json --output_json` applies an already-approved selection. The outer payload contains `request_id` and `application`. Application contains `items`, `documents`, `expected_heads` and `authorization`. Each selected item names `entity_id`, `revision_id` and `revision_sha256`; each authorization names the existing Scope `qa_id` and its `content_hash`. Expected heads map selected entity IDs to their current published revision or null.

Hashes are calculated during each draft save. `kaizen.py manage rules hash --output_json` checks published integrity without writes; add `--state draft` to inspect pending revisions. A hash match never supplies Scope authorization. Successful management writes refresh disclosure from the completed published selection; drafts remain unserved.

### Critical items

Rules and definitions share the optional item field `metadata.critical`, the list of instruction files the item renders into: `["all"]` alone, or one or more of `claude` for CLAUDE.md and `agents` for AGENTS.md, each once. Project rules and definitions accept it, and machine rules refuse it. Omission keeps conditional loading.

A published critical item shows in full under `## Critical Rules and Definitions` in each file its list names, grouped under its document's title. In the shared bootstrap template, put `{{critical:definitions}}` and `{{critical:rules}}` in that section, each on its own line. A kind with no selected critical items adds no text. Selection follows the document's declared `kind` (`rules` or `definitions`), scope and targets; sources may use any filename.

A document's `targets` list takes the same values and names the files its progressive disclosure line appears in. It bounds the document's critical items: unless the targets are `["all"]`, an item's list names only files among them. Drafts remain unserved, and machine items are excluded.

### Draft items

Rules and definitions share the optional item field `metadata.status`, whose one value is `draft`. A published item in draft stays in its document at its place with its heading marked `(draft)`, and it has no effect. It renders into no instruction file, a machine rule in draft adds neither guidance nor protection, and `return` shows the status in its metadata. The status belongs to a published revision, unlike a draft revision, which stays unpublished until its application. An edit that sets or removes the field publishes through Scope like any other edit, and removing it returns the item to force.

### Containers and numbering

Published Markdown uses ordinary headings and item comments containing entity_id and authored metadata. One doctrine_manifest.json in the first configured source root carries revision and predecessor digests, exact UTF-8 body lengths, positions and definition terms. Copy the manifest with the documents for portable verification and import. Publication and recovery journal them together; full history and approval remain in the control database. The body begins after its opening comment line ending; two separator line endings precede its closing comment. Equivalent cosmetic framing preserves item identity and revision, while the published file fingerprint still detects edits. Noncritical content requires a document load_when instruction. Host-specific critical items apply only to their selected hosts.

A first item needs a Scope-owned document operation. Each application document wrapper contains `operation`, `expected_revision_id` and `expected_file_sha256`; null identifies an absent published revision or file. The operation contains `path`, complete versioned `metadata`, ordered `members` and `framing`. Members select exact item revisions. Framing is a list of literal `text`, one `document_metadata: true` slot and one `entity_id` slot per member. Scope authorization identifies the complete wrapper hash. Document metadata supplies identity, kind, title, coverage, loading condition, edit ownership, scope and targets. Human-only sources reject management writes.

`edit` with `target: "number"`, `"order"` or `"move"` saves an atomic placement mapping. Supply `request_id`, `assignments` and `documents`. Each assignment names its entity, expected revision and new display ID, order or complete destination placement. Documents map each affected document ID to its `path` and `metadata`. Include both sides of a rotation; order/move includes every item in the affected documents. Permanent identities survive number reuse. Return the resulting revisions before applying the approved mapping.

### Sync and interrupted application

`kaizen.py manage rules sync --input_json sync.json --output_json` takes `request_id`, supplied `source_path`, destination `path` and `document`, with optional `first_order`. Sync retains the supplied original and handles each rule or definition independently. Review each saved draft with `return`; the approved selection rebuilds the destination document. First-install `sync` with `published_snapshot: true` and `request_id` verifies existing published source hashes and records their available provenance without inventing approval history.

For an interrupted application, `hash --apply` takes its original `request_id` and `recovery: "resume"` or `"restore"`. Changed source bytes, identity or configuration require resolving the reported finding before recovery. To restore a published document after a manual edit, `hash --apply` takes a new `request_id` and `repair`, a list of `document_id`, published `revision_id` and current `observed_sha256`; the observed edit is archived before restoration. Sync the observed content into individual drafts when it should become a proposed revision.
### Source conversion

For a coordinated template change, `rules edit --apply` accepts `request_id` and `migration`. Migration contains the mixed rule/definition `application` and the `template`.

A template object contains `path: "docs/BOOTSTRAP.md"`, exact authored `content`, the current file's `expected_sha256`, and `authorization` naming one owner or joint Scope answer. That answer selects the exact template path and SHA-256 with the same selection block as `manage bootstrap sync`. Prepare the candidate in a work file; do not sync it ahead of its new rules.

The publication renders the selected template and doctrine together, journals every file, and commits the template generation with the item and document heads in one database transaction. The prior template stays served before that commit. `hash --apply` with the same request and `recovery: "resume"` or `"restore"` recovers interrupted file promotion; intervening source edits are refused.

A human-owned structural document is admitted with a `preserve: true` operation and its exact members; this never writes the source. `rules sync` with `request_id` and `path` alone, the configured path of a source, records its current exact spans as drafts chained to each item's head without modifying the file, so an edit to such a document publishes through the same preserve operation. Withheld items may leave gaps in stored positions without changing approved revisions.

### Design references and machine rules

Rules alone manages marked HTML design references. Its Scope-owned document operation uses `path`, design-reference `metadata` and exact HTML `content`. Supplied design HTML uses `rules sync --apply` with `source_path`, `request_id` and the approved `application`.

Machine rules use `--scope machine` and the installed repository's git-ignored `user/files/machine_rules/` folder, with `machine_rules.md` as the default. Additional marked files use the same folder. Metadata binds the runtime-derived operating-system installation digest; a mismatch is reported for user disposition without automatically editing or adopting files.

Machine rules are context for Kaizen-driven local-model sessions and are excluded from public instruction outputs and automatic exchange. Explicit protected-folder metadata on the same rule item supplies automatic write restrictions; prose is not parsed into executable restrictions. Item ownership applies to machine files as well.
