# `kaizen_components/reprose_engine/markdown`

[Up: `kaizen_components/reprose_engine`](../reprose_engine.md) · [Codebase wiki](../../CODEBASE_WIKI.md)

Source-owned Markdown parsing, span selection, and byte-exact rendering.

## Files

- `__init__.py`: Source-owned Markdown parsing, span selection, and byte-exact rendering.
- `block_containers.py`: Resolve fence, blockquote, indentation, and list-continuation boundaries on a line.
- `block_patterns.py`: Compiled patterns for Markdown block structure, inline tokens, and reference constructs.
- `code_detection.py`: Decide whether text is rewriteable prose or functional code, declaration, formula, or link.
- `cpp_patterns.py`: Compiled patterns recognising C++ and flattened-declaration syntax inside prose.
- `declaration_syntax.py`: Distinguish flattened C++ parameter declarations from narrative parentheses.
- `document_api.py`: Parse, validate, render, and package a source-owned Markdown document.
- `document_model.py`: Span, document, and internal record types the source-owned Markdown parser publishes.
- `doxygen_patterns.py`: Compiled patterns and command tables describing Doxygen operand and no-operand shapes.
- `doxygen_scan.py`: Locate Doxygen command, operand, reference, and remainder ranges inside a physical line.
- `inline_ranges.py`: Mark the inline constructs a rewrite must preserve and the visible text it may rewrite.
- `line_analysis.py`: Classify every physical line into containers, fences, paragraphs, headings, and prose views.
- `link_scanner.py`: Resolve Markdown link constructs and project a line to the text a renderer makes visible.
- `segment_builder.py`: Assemble ordered rewriteable prose segments and their stable span identifiers.
- `table_analysis.py`: Decide which pipe-delimited regions are narrative tables and which columns carry prose.
- `table_lexer.py`: Lex pipe-delimited rows into cells, honouring C++ literals, operators, and container prefixes.
- `text_scanning.py`: Primitive scanning over one Markdown text: escapes, inline-code spans, and range merging.

## Command areas whose handler reaches this folder

- [`kaizen.py manage engines`](../../../CLI/MANAGE/engines/CLI_MANAGE_engines.md)

## Calls into other folders, as caller and callee pairs

- [`kaizen_components/reprose_engine/classification`](classification.md): 32
- [`kaizen_components`](../../kaizen_components.md): 1

## Calls from other folders, as caller and callee pairs

- [`tests/reprose`](../../tests/reprose.md): 148
- [`kaizen_components/reprose_engine/verification`](verification.md): 9
- [`kaizen_components/reprose_engine/classification`](classification.md): 6
- [`kaizen_components/reprose_engine/analysis`](analysis.md): 4
- [`kaizen_components/reprose_engine/campaign`](campaign.md): 3
- [`kaizen_components/manage`](../manage.md): 1
- [`kaizen_components/reprose_engine/conformance`](conformance.md): 1
