# `kaizen_components/session_import/claude_code`

[Up: `kaizen_components/session_import`](../session_import.md) · [Codebase wiki](../../CODEBASE_WIKI.md)

claude_code transcript parsing and persistence.

## Files

- `__init__.py`: claude_code transcript parsing and persistence.
- `attachments.py`: Project observed attachment context and metadata; hash source file and tool-schema bodies.
- `content.py`: Retain safe visible content while hashing each complete original part value.
- `events.py`: Named event metadata fields with bounded searchable values and original source hashes.
- `identity.py`: Stable identities and explicit parent relationships for Claude transcript sources.
- `messages.py`: Explicit message and tool-envelope metadata alongside canonical message content.
- `parser.py`: Parse Claude transcript identities, source occurrences, and bounded searchable content.
- `results.py`: Bounded result projections with hashes of the complete source output elements.
- `schema.py`: DDL for the eleven Claude transcript tables.
- `writer.py`: Write a parsed Claude transcript into the eleven Claude tables.

## Calls into other folders, as caller and callee pairs

- [`kaizen_components/session_import`](../session_import.md): 24
- [`kaizen_components`](../../kaizen_components.md): 1

## Calls from other folders, as caller and callee pairs

- [`tests/records`](../../tests/records.md): 13
