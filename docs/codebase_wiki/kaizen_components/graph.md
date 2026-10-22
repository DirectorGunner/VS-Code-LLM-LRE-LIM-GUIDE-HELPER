# `kaizen_components/graph`

[Up: `kaizen_components`](../kaizen_components.md) · [Codebase wiki](../CODEBASE_WIKI.md)

Graph components. One graph type exists, the knowledge graph under ``knowledge``; a further type joins as a sibling subpackage, and code shared between types is extracted here when a second type shows what is shared.

## Folders

- [`kaizen_components/graph/knowledge`](graph/knowledge.md): The knowledge graph of a selected folder: packages, files, classes, functions and document sections with parent containment, and calls with source evidence over the current snapshot and optional retained Git history.
- [`kaizen_components/graph/languages`](graph/languages.md): Language text owned by kaizen_components/graph.

## Files

- `__init__.py`: Graph components.

## Command areas whose handler reaches this folder

- [`kaizen.py manage graph`](../../CLI/MANAGE/graph/CLI_MANAGE_graph.md)

## Calls into other folders, as caller and callee pairs

- [`kaizen_components`](../kaizen_components.md): 84
- [`kaizen_components/orchestration`](orchestration.md): 2

## Calls from other folders, as caller and callee pairs

- [`tests/knowledge_graph`](../tests/knowledge_graph.md): 223
- [`kaizen_components/manage`](manage.md): 31
- [`tests/records`](../tests/records.md): 17
- [`tests/benchmarks/graph/knowledge`](../tests/benchmarks/graph/knowledge.md): 8
- [`tests`](../tests.md): 3
