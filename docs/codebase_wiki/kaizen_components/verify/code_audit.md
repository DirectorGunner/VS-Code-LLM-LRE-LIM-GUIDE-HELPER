# `kaizen_components/verify/code_audit`

[Up: `kaizen_components/verify`](../verify.md) · [Codebase wiki](../../CODEBASE_WIKI.md)

Deterministic authored-code audit services.

## Files

- `__init__.py`: Deterministic authored-code audit services.
- `checks.py`: Deterministic KAI-202, KAI-205, and KAI-206 checks, and the family-independence check that keeps each family folder of kaizen_components from importing another.
- `command.py`: Code audit command surface.
- `lint_record.py`: The lint record: for each file a lint of a path or paths checked, its content hash, its finding count and when it was checked, one row per file updated in place, because it is a measurement and not a record of history.
- `pyrefly_check.py`: Pyrefly type checks of the Python files a lint audits.
- `reviewer.py`: Optional filename-purpose label review through a chat model served by the selected runtime.
- `settings.py`: Resolve the audit's numeric limits from configuration.toml, fail-closed.
- `source_projection.py`: Deterministic comment-free source projection for filename-purpose review.
- `store.py`: Code audit run lifecycle and last-complete snapshot reads.
- `token_calculator.py`: Model-free token calculator for text and files.
- `tokens.py`: Fixed, hash-verified whole-file tokenizer for KAI-202.
- `typescript.py`: Repository-configured TypeScript and checked-JavaScript independence checks.

## Command areas whose handler reaches this folder

- [`kaizen.py verify audit`](../../../CLI/VERIFY/audit/CLI_VERIFY_audit.md)

## Calls into other folders, as caller and callee pairs

- [`kaizen_components`](../../kaizen_components.md): 92
- [`kaizen_components/verify`](../verify.md): 11
- [`kaizen_components/database_lifecycle`](../database_lifecycle.md): 9
- [`kaizen_components/code_vectors`](../code_vectors.md): 2

## Calls from other folders, as caller and callee pairs

- [`tests/records`](../../tests/records.md): 29
- [`tests`](../../tests.md): 15
- [`kaizen_components/verify`](../verify.md): 6
