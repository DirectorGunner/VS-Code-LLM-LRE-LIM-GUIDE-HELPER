# `kaizen_components/session_import/codex`

[Up: `kaizen_components/session_import`](../session_import.md) · [Codebase wiki](../../CODEBASE_WIKI.md)

codex transcript parsing and persistence.

## Files

- `__init__.py`: codex transcript parsing and persistence.
- `context.py`: Bounded named context fields and hash-only rendered instruction bodies.
- `history.py`: Compaction source-history metadata and bounded content without inferred links.
- `items.py`: Named semantic projections for completed Codex timeline items.
- `metadata.py`: Explicit supplemental Codex fields observed in transcript structure inventories.
- `parser.py`: Parse Codex rollout identity, source occurrences, bounded content, and relationships.
- `payloads.py`: Explicit Codex payload mappings with bounded text and omitted binary bodies.
- `schema.py`: DDL for the twelve Codex rollout tables.
- `writer.py`: Persist Codex source occurrences and deterministic compaction relationships.

## Calls into other folders, as caller and callee pairs

- [`kaizen_components/session_import`](../session_import.md): 27
- [`kaizen_components`](../../kaizen_components.md): 1

## Calls from other folders, as caller and callee pairs

- [`tests/records`](../../tests/records.md): 15
