# kaizen.py manage vector

Vector-store generations: rebuild, activate, reconcile, prune. Rebuild writes whole-file and source-chunk vectors to searchable payloads, with optional file selection limits. Partial coverage remains resumable; activation requires complete compatible profiles and owner confirmation. Prune removes one inactive profile's embedding and status rows.

Open a verb page for its complete command reference.

| Verb | Purpose | Open |
| --- | --- | --- |
| `search` | Reports the code-vector store's build, profile and capacity state with its warnings, or the rows matching text; it does not search code. Use when checking vector coverage before relying on code-vector search. | [CLI_MANAGE_vector_search.md](CLI_MANAGE_vector_search.md) |
| `rebuild` | Embeds the project's files as whole-file and source-chunk vectors into searchable payloads, optionally bounded by a path prefix or a file limit, resuming partial coverage. Use after code changes, when `manage vector search` reports missing or stale coverage. | [CLI_MANAGE_vector_rebuild.md](CLI_MANAGE_vector_rebuild.md) |
| `activate` | Probes and activates one exact reranker model revision for code-vector search, the configured revision when none is named. Use after installing a new reranker revision. | [CLI_MANAGE_vector_activate.md](CLI_MANAGE_vector_activate.md) |
| `reconcile` | Converges the vector shard onto the control inventory: drops payloads and status rows of files that left it, adds missing status rows, and clears a stale build interrupt marker. Use when `manage vector search` reports drift between the shard and the inventory. | [CLI_MANAGE_vector_reconcile.md](CLI_MANAGE_vector_reconcile.md) |
| `prune` | Removes one inactive vector profile's embedding and status rows; the active profile is refused. Use when a superseded embedding profile's vectors are no longer needed. | [CLI_MANAGE_vector_prune.md](CLI_MANAGE_vector_prune.md) |
