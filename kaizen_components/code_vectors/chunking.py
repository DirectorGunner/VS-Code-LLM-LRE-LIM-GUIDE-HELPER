"""Split one source file into the syntactic blocks a chunk vector is taken over.

A chunk is a function, a class, or a run of module-level statements, because those are the units a
reader asks about and the units whose text means something on its own. The blocks TILE the file: each
one starts where the previous ended, so a comment or a blank run between two definitions belongs to
the block it precedes and no line of the file is outside every chunk.

A file whose syntax cannot be parsed, and a file in a language with no parser here, is one chunk. That
is the honest projection: nothing is claimed about structure that was not read.
"""

from __future__ import annotations

import ast
import hashlib
from dataclasses import dataclass

_PYTHON_SUFFIXES = frozenset({".py", ".pyi", ".pyw"})
_BLOCK_NODES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)


@dataclass(frozen=True)
class SourceChunk:
    """One block of one file: its inclusive 1-based line span, its exact text, and that text's hash."""

    start_line: int
    end_line: int
    sha256: str
    text: str


def _module_spans(text: str) -> list[tuple[int, int]]:
    """Each top-level definition's span, with the statements between them coalesced into one block."""

    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError):
        return []
    spans: list[tuple[int, int]] = []
    run: tuple[int, int] | None = None
    for node in tree.body:
        decorators = [item.lineno for item in getattr(node, "decorator_list", [])]
        start = min([node.lineno, *decorators])
        end = max(node.end_lineno or start, start)
        if isinstance(node, _BLOCK_NODES):
            if run is not None:
                spans.append(run)
                run = None
            spans.append((start, end))
        elif run is None:
            run = (start, end)
        else:
            run = (run[0], max(run[1], end))
    if run is not None:
        spans.append(run)
    return spans


def _tiled(spans: list[tuple[int, int]], total: int) -> list[tuple[int, int]]:
    """Close the gaps between ordered spans so every line of the file lands in exactly one block."""

    tiled: list[tuple[int, int]] = []
    cursor = 1
    for _start, end in spans:
        if end < cursor:
            continue
        tiled.append((cursor, end))
        cursor = end + 1
    if cursor <= total:
        if tiled:
            tiled[-1] = (tiled[-1][0], total)
        else:
            tiled.append((cursor, total))
    return tiled


def chunk_source(text: str, suffix: str) -> tuple[SourceChunk, ...]:
    """Project one decoded source file into its chunks, in file order.

    ``text`` carries LF line endings; ``suffix`` is the file's extension, which selects the parser.
    A file with no non-whitespace content has no chunks, because there is nothing to embed.
    """

    if not text.strip():
        return ()
    lines = text.splitlines()
    spans = _module_spans(text) if suffix.casefold() in _PYTHON_SUFFIXES else []
    tiled = _tiled(spans, len(lines)) or [(1, len(lines))]
    chunks: list[SourceChunk] = []
    for start, end in tiled:
        block = "\n".join(lines[start - 1:end])
        if not block.strip():
            continue
        chunks.append(SourceChunk(
            start, end, hashlib.sha256(block.encode("utf-8")).hexdigest(), block,
        ))
    return tuple(chunks)


__all__ = ["SourceChunk", "chunk_source"]
