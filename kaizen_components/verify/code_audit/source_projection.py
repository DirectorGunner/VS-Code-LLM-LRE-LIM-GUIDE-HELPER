"""Deterministic comment-free source projection for filename-purpose review."""

from __future__ import annotations

import ast
import io
import tokenize
from pathlib import Path

from kaizen_components.paths import shown_error, shown_path


PROJECTION_VERSION = "comment-free-v1"

_PYTHON_SUFFIXES = frozenset({".py", ".pyi", ".pyw"})
_HASH_SUFFIXES = frozenset({
    ".ex", ".exs", ".pl", ".pm", ".ps1", ".psd1", ".psm1", ".r", ".rb", ".sh",
    ".tcl", ".yaml", ".yml",
})
_C_LINE_SUFFIXES = frozenset({
    ".c", ".cjs", ".cpp", ".cs", ".dart", ".go", ".groovy", ".h", ".hpp", ".java",
    ".js", ".jsx", ".kt", ".kts", ".m", ".mjs", ".mm", ".proto", ".rs", ".scala",
    ".sol", ".swift", ".ts", ".tsx", ".vue", ".svelte", ".zig",
})
_HASH_SOURCE_NAMES = frozenset({
    "cmakelists.txt", "dockerfile", "justfile", "makefile",
})


def _python_docstring_spans(tree: ast.AST) -> set[tuple[int, int, int, int]]:
    spans: set[tuple[int, int, int, int]] = set()
    owners = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
    for node in ast.walk(tree):
        if not isinstance(node, owners) or not node.body:
            continue
        first = node.body[0]
        if not isinstance(first, ast.Expr):
            continue
        value = first.value
        if not isinstance(value, ast.Constant) or not isinstance(value.value, str):
            continue
        spans.add((
            first.lineno,
            first.col_offset,
            first.end_lineno or first.lineno,
            first.end_col_offset or first.col_offset,
        ))
    return spans


def _strip_python(source: str, path: Path) -> str:
    try:
        spans = _python_docstring_spans(ast.parse(source, filename=str(path)))
        tokens = tokenize.generate_tokens(io.StringIO(source).readline)
        kept: list[tokenize.TokenInfo] = []
        for token in tokens:
            if token.type == tokenize.COMMENT:
                continue
            if token.type == tokenize.STRING and (*token.start, *token.end) in spans:
                continue
            kept.append(token)
        projected = tokenize.untokenize(kept)
        if any(
            token.type == tokenize.COMMENT
            for token in tokenize.generate_tokens(io.StringIO(projected).readline)
        ):
            raise ValueError("comment projection left a Python comment")
        if _python_docstring_spans(ast.parse(projected, filename=str(path))):
            raise ValueError("comment projection left a Python docstring")
        return projected
    except (IndentationError, SyntaxError, tokenize.TokenError) as error:
        raise ValueError(f"{shown_path(Path(path))}: Python comments could not be stripped: {shown_error(error)}") from error


def _blank(buffer: list[str], start: int, end: int) -> None:
    for index in range(start, end):
        if buffer[index] not in {"\r", "\n"}:
            buffer[index] = " "


def _strip_delimited(
    source: str,
    *,
    line_markers: tuple[str, ...],
    block_markers: tuple[tuple[str, str], ...],
    quotes: tuple[str, ...] = ("'", '"', "`"),
    escapes: tuple[str, ...] = ("\\", "`"),
) -> str:
    buffer = list(source)
    line_markers = tuple(sorted(line_markers, key=len, reverse=True))
    block_markers = tuple(sorted(block_markers, key=lambda pair: len(pair[0]), reverse=True))
    quote: str | None = None
    block_end: str | None = None
    index = 0
    while index < len(source):
        if block_end is not None:
            if source.startswith(block_end, index):
                _blank(buffer, index, index + len(block_end))
                index += len(block_end)
                block_end = None
            else:
                _blank(buffer, index, index + 1)
                index += 1
            continue
        character = source[index]
        if quote is not None:
            if character in escapes and index + 1 < len(source):
                index += 2
                continue
            if source.startswith(quote + quote, index):
                index += len(quote) * 2
                continue
            if source.startswith(quote, index):
                index += len(quote)
                quote = None
            else:
                index += 1
            continue
        matched_block = next(
            (pair for pair in block_markers if source.startswith(pair[0], index)),
            None,
        )
        if matched_block is not None:
            _blank(buffer, index, index + len(matched_block[0]))
            index += len(matched_block[0])
            block_end = matched_block[1]
            continue
        matched_line = next(
            (marker for marker in line_markers if source.startswith(marker, index)),
            None,
        )
        if matched_line is not None:
            end = source.find("\n", index)
            end = len(source) if end < 0 else end
            _blank(buffer, index, end)
            index = end
            continue
        matched_quote = next(
            (candidate for candidate in quotes if source.startswith(candidate, index)),
            None,
        )
        if matched_quote is not None:
            quote = matched_quote
            index += len(matched_quote)
            continue
        index += 1
    if block_end is not None:
        raise ValueError("source contains an unterminated block comment")
    return "".join(buffer)


def _strip_prefixed_lines(source: str, prefixes: tuple[str, ...]) -> str:
    projected: list[str] = []
    for line in source.splitlines(keepends=True):
        body = line.rstrip("\r\n")
        ending = line[len(body):]
        stripped = body.lstrip().casefold()
        if any(
            stripped == prefix
            or stripped.startswith(prefix + " ")
            or (prefix == "::" and stripped.startswith(prefix))
            for prefix in prefixes
        ):
            projected.append(" " * len(body) + ending)
        else:
            projected.append(line)
    return "".join(projected)


def strip_comments(source: str, path: Path) -> str:
    """Remove comments and Python docstrings without changing source line boundaries."""

    suffix = path.suffix.casefold()
    name = path.name.casefold()
    if suffix in _PYTHON_SUFFIXES:
        return _strip_python(source, path)
    if suffix in {".bat", ".cmd"}:
        return _strip_prefixed_lines(source, ("rem", "::"))
    if name == "sconstruct":
        return _strip_python(source, path)
    if name == "jenkinsfile":
        return _strip_delimited(
            source, line_markers=("//",), block_markers=(("/*", "*/"),),
        )
    if suffix == ".sql":
        return _strip_delimited(
            source, line_markers=("--",), block_markers=(("/*", "*/"),), quotes=("'", '"'),
        )
    if suffix == ".lua":
        return _strip_delimited(
            source, line_markers=("--",), block_markers=(("--[[", "]]"),),
        )
    if suffix in {".html", ".htm", ".xml"}:
        return _strip_delimited(
            source, line_markers=(), block_markers=(("<!--", "-->"),), quotes=("'", '"'),
        )
    if suffix in {".css"}:
        return _strip_delimited(
            source, line_markers=(), block_markers=(("/*", "*/"),),
        )
    if suffix in {".less", ".scss"}:
        return _strip_delimited(
            source, line_markers=("//",), block_markers=(("/*", "*/"),),
        )
    if suffix in {".fs", ".fsx"}:
        return _strip_delimited(
            source, line_markers=("//",), block_markers=(("(*", "*)"),),
        )
    if suffix == ".php":
        return _strip_delimited(
            source, line_markers=("//", "#"), block_markers=(("/*", "*/"),),
        )
    if suffix in {".ini"}:
        return _strip_delimited(
            source, line_markers=("#", ";"), block_markers=(), quotes=("'", '"'),
        )
    if suffix in {".toml"} or suffix in _HASH_SUFFIXES or name in _HASH_SOURCE_NAMES:
        blocks = (("<#", "#>"),) if suffix in {".ps1", ".psd1", ".psm1"} else ()
        return _strip_delimited(source, line_markers=("#",), block_markers=blocks)
    if suffix in {".asm", ".s"}:
        return _strip_delimited(
            source, line_markers=(";", "#"), block_markers=(), quotes=('"',),
        )
    if suffix == ".vb":
        without_rem = _strip_prefixed_lines(source, ("rem",))
        return _strip_delimited(
            without_rem, line_markers=("'",), block_markers=(), quotes=('"',),
        )
    if suffix in _C_LINE_SUFFIXES:
        blocks = (("/*", "*/"), ("<!--", "-->")) if suffix in {".vue", ".svelte"} else (("/*", "*/"),)
        return _strip_delimited(source, line_markers=("//",), block_markers=blocks)
    if suffix == ".json":
        return source
    return _strip_delimited(
        source, line_markers=("//",), block_markers=(("/*", "*/"),),
    )


__all__ = ["PROJECTION_VERSION", "strip_comments"]
