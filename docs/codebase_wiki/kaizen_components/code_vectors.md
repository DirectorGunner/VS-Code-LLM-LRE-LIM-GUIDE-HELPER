# `kaizen_components/code_vectors`

[Up: `kaizen_components`](../kaizen_components.md) · [Codebase wiki](../CODEBASE_WIKI.md)

Code-vector lifecycle package.

## Folders

- [`kaizen_components/code_vectors/languages`](code_vectors/languages.md): Language text owned by kaizen_components/code_vectors.

## Files

- `__init__.py`: Code-vector lifecycle package.
- `capacity.py`: Code-vector Float32 storage calibration and exact current-inventory capacity projection.
- `chunking.py`: Split one source file into the syntactic blocks a chunk vector is taken over.
- `configuration.py`: Code-vector runtime and model selection from the repository configuration.
- `control_schema.py`: Code-vector control-database schema for non-payload vector profile state.
- `embedding.py`: Exact local Qwen3 embedding runtime, workspace-confined source resolution and model-root-confined snapshot resolution.
- `generation.py`: Local Qwen Float32 code-vector generation with fenced, idempotent Turso batches.
- `generation_files.py`: File selection, status and chunk commits of code-vector generation: the sources in scope, their verification and the fenced batches.
- `integrity.py`: Application-level integrity invariants for code audit inventory references and the code-vector plane.
- `maintenance.py`: Code-vector shard maintenance for stale code audit inventory references.
- `model_artifacts.py`: Model-free size reporting for code-vector model snapshots under the declared model roots.
- `model_runtime.py`: Shared precision, context, and placement guards for local code-vector model runtimes.
- `profiles.py`: Code-vector model-profile, build-lease, capacity, validation, and promotion lifecycle.
- `promotion.py`: Owner-gated code-vector profile-pair activation, smoke recovery, and rollback cleanup.
- `reranker.py`: Exact local Qwen3 reranker runtime and separately governed code-vector profile activation.
- `reranker_benchmark.py`: Database-free code-vector reranker activation benchmark and exact-context proof.
- `search.py`: Exact-profile code-vector cosine search and optional ephemeral Qwen reranking.
- `shard_schema.py`: Per-corpus Turso vector-shard schema: DDL and typed op SQL per corpus type.
- `status.py`: Model-free code-vector status and structured Agent Kaizen Bell projections.
- `status_projection.py`: The code-vector no-start status projection: shard facts, timestamped, in the control database.

## Command areas whose handler reaches this folder

- [`kaizen.py manage vector`](../../CLI/MANAGE/vector/CLI_MANAGE_vector.md)
- [`kaizen.py verify audit`](../../CLI/VERIFY/audit/CLI_VERIFY_audit.md)
- [`kaizen.py verify database`](../../CLI/VERIFY/database/CLI_VERIFY_database.md)

## Calls into other folders, as caller and callee pairs

- [`kaizen_components`](../kaizen_components.md): 217
- [`kaizen_components/database_lifecycle`](database_lifecycle.md): 23

## Calls from other folders, as caller and callee pairs

- [`tests/records`](../tests/records.md): 33
- [`tests`](../tests.md): 19
- [`kaizen_components`](../kaizen_components.md): 12
- [`kaizen_components/manage`](manage.md): 9
- [`kaizen_components/verify/code_audit`](verify/code_audit.md): 2
- [`kaizen_components/database_lifecycle`](database_lifecycle.md): 1
