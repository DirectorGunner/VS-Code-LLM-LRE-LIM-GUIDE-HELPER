"""Deterministic ARC-043 parsing, authored-code discovery, and physical-line metrics."""

from __future__ import annotations

import ast
import hashlib
import io
import os
import re
import tokenize
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from typing import Iterable

from .code_audit.classification import (
    EXCLUDED_DIRECTORIES,
    EXCLUDED_ROOTS,
    SOURCE_NAMES,
    SOURCE_SUFFIXES,
    NonCodeTargetError,
    classify_file,
)

RULE_ID = "ARC-043"
METRICS_VERSION = 2
DEFAULT_TARGET_LINES = 500
DEFAULT_MAXIMUM_LINES = 800
DEFAULT_TARGET_CHARACTERS = 500
DEFAULT_MAXIMUM_CHARACTERS = 800

CODE_SUFFIXES = SOURCE_SUFFIXES
CODE_NAMES = SOURCE_NAMES
ALWAYS_EXCLUDED_ROOTS = EXCLUDED_ROOTS
ALWAYS_EXCLUDED_NAMES = EXCLUDED_DIRECTORIES

_TARGET_LINES = (
    re.compile(r"\bbelow\s+a\s+([0-9][0-9,]*)\s+(?:code[- ]?)?line\s+target\b", re.I),
    re.compile(r"\b([0-9][0-9,]*)\s+(?:code[- ]?)?line\s+target\b", re.I),
)
_MAXIMUM_LINES = (
    re.compile(r"\bmust\s+stay\s+below\s+([0-9][0-9,]*)\s+(?:code[- ]?)?lines?\b", re.I),
    re.compile(r"\bmust\b[^.;]{0,48}\b([0-9][0-9,]*)\s+(?:code[- ]?)?line\s+(?:ceiling|maximum)\b", re.I),
)
_TARGET_CHARACTERS = (
    re.compile(r"\bshould\s+(?:contain\s+)?at\s+most\s+([0-9][0-9,]*)\s+unicode\s+code\s+points?\b", re.I),
    re.compile(r"\b([0-9][0-9,]*)\s+(?:character|unicode\s+code\s+point)\s+(?:target|should)\b", re.I),
)
_MAXIMUM_CHARACTERS = (
    re.compile(r"\bmust\s+(?:contain\s+)?at\s+most\s+([0-9][0-9,]*)\s+unicode\s+code\s+points?\b", re.I),
    re.compile(r"\b([0-9][0-9,]*)\s+(?:character|unicode\s+code\s+point)\s+(?:ceiling|maximum)\b", re.I),
)


class AuditError(RuntimeError):
    """Raised when a complete, trustworthy audit cannot be produced."""


@dataclass(frozen=True)
class AuditLimits:
    """ARC-043 numeric limits and their authority evidence."""

    target_lines: int
    maximum_lines: int
    target_characters: int
    maximum_characters: int
    source: str
    rule_text: str
    architecture_sha256: str


@dataclass(frozen=True)
class LineMetrics:
    """Disjoint physical-line projections; blank lines appear only in ``total``."""

    total: int
    comments_and_docstrings: int
    code: int


@dataclass(frozen=True)
class CodeLine:
    """One physical source line; comment/docstring-only and code flags never overlap."""

    number: int
    text: str
    sha256: str
    character_count: int
    blank: bool
    comment_or_docstring: bool
    code: bool


@dataclass(frozen=True)
class AuditedFile:
    """One code file projected into portable identity, metrics, hashes, and physical lines."""

    absolute_path: Path
    directory_path: str
    filename: str
    total_line_count: int
    comment_docstring_line_count: int
    code_line_count: int
    content_sha256: str
    metrics_version: int
    last_checked: str
    lines: tuple[CodeLine, ...]

    @property
    def devroot_relative_file(self) -> str:
        return f"{self.directory_path}/{self.filename}" if self.directory_path else self.filename


class _ArcParser(HTMLParser):
    """Capture the one structured ARC-043 list item."""

    _VOID = frozenset({"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"})

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.active = False
        self.depth = 0
        self.parts: list[str] = []
        self.rules: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self.active:
            if tag == "br":
                self.parts.append(" ")
            if tag not in self._VOID:
                self.depth += 1
        elif tag == "li" and dict(attrs).get("id") == RULE_ID:
            self.active, self.depth, self.parts = True, 1, []

    def handle_endtag(self, tag: str) -> None:
        if not self.active or tag in self._VOID:
            return
        self.depth -= 1
        if self.depth == 0:
            self.rules.append(re.sub(r"\s+", " ", "".join(self.parts)).strip())
            self.active = False

    def handle_data(self, data: str) -> None:
        if self.active:
            self.parts.append(data)


def _one_number(patterns: Iterable[re.Pattern[str]], text: str, label: str) -> int | None:
    values = {
        int(value.replace(",", ""))
        for pattern in patterns
        for value in pattern.findall(text)
    }
    if len(values) > 1:
        raise AuditError(f"{RULE_ID} has conflicting {label} values: {sorted(values)}")
    return next(iter(values), None)


def parse_limits(architecture: Path) -> AuditLimits:
    """Parse ARC-043, independently defaulting any numeric value it does not state."""

    try:
        source = architecture.read_bytes()
        text = source.decode("utf-8")
    except (OSError, UnicodeError) as error:
        raise AuditError(f"cannot read architecture authority {architecture}: {error}") from error
    parser = _ArcParser()
    parser.feed(text)
    parser.close()
    if parser.active:
        raise AuditError(f"{RULE_ID} definition is unclosed")
    if len(parser.rules) > 1:
        raise AuditError(f"duplicate {RULE_ID} definitions found")
    rule = parser.rules[0] if parser.rules else ""
    code_line_rule = re.sub(
        r"\bcomment/docstring(?:-only| only)?\s+lines?\b[^.;]*(?:[.;]|$)",
        "",
        rule,
        flags=re.I,
    )
    values = (
        _one_number(_TARGET_LINES, code_line_rule, "code-line target"),
        _one_number(_MAXIMUM_LINES, code_line_rule, "code-line maximum"),
        _one_number(_TARGET_CHARACTERS, rule, "character target"),
        _one_number(_MAXIMUM_CHARACTERS, rule, "character maximum"),
    )
    resolved = (
        values[0] if values[0] is not None else DEFAULT_TARGET_LINES,
        values[1] if values[1] is not None else DEFAULT_MAXIMUM_LINES,
        values[2] if values[2] is not None else DEFAULT_TARGET_CHARACTERS,
        values[3] if values[3] is not None else DEFAULT_MAXIMUM_CHARACTERS,
    )
    if resolved[0] >= resolved[1] or resolved[2] >= resolved[3]:
        raise AuditError(f"{RULE_ID} target values must be lower than their MUST maxima")
    labels = ("line target", "line maximum", "character target", "character maximum")
    found = [label for label, value in zip(labels, values) if value is not None]
    defaults = [label for label in labels if label not in found]
    source_label = RULE_ID if not defaults else f"{RULE_ID} plus defaults ({', '.join(defaults)})"
    return AuditLimits(*resolved, source_label, rule, hashlib.sha256(source).hexdigest())


def _is_link(path: Path) -> bool:
    return path.is_symlink() or bool(getattr(path, "is_junction", lambda: False)())


def normalize_excludes(values: Iterable[str]) -> frozenset[str]:
    """Normalize additional workspace-relative exclusion paths and reject traversal."""

    normalized: set[str] = set()
    for raw in values:
        value = str(raw).replace("\\", "/").strip("/")
        parts = value.split("/") if value else []
        if not parts or any(part in {"", ".", ".."} for part in parts):
            raise AuditError(f"invalid exclusion path: {raw!r}")
        normalized.add("/".join(parts).casefold())
    return frozenset(normalized)


def _excluded(path: Path, workspace: Path, additional: frozenset[str]) -> bool:
    relative = path.relative_to(workspace).as_posix()
    key = relative.casefold()
    first = key.split("/", 1)[0]
    return (
        first in ALWAYS_EXCLUDED_ROOTS
        or path.name.casefold() in ALWAYS_EXCLUDED_NAMES
        or any(key == item or key.startswith(item + "/") for item in additional)
    )


def is_code_file(path: Path) -> bool:
    """Compatibility predicate using the file's parent as the selected workspace."""

    return classify_file(path, path.parent).is_code


def discover_code_files(
    workspace: Path,
    *,
    targets: Iterable[Path] = (),
    additional_excludes: Iterable[str] = (),
    classification_summary: dict[str, int] | None = None,
) -> tuple[Path, ...]:
    """Discover code files deterministically without following links or excluded directories."""

    workspace = workspace.resolve(strict=True)
    if not workspace.is_dir() or _is_link(workspace):
        raise AuditError(f"workspace root must be a real directory: {workspace}")
    excludes = normalize_excludes(additional_excludes)
    requested = tuple(targets)
    roots = requested or (workspace,)
    found: set[Path] = set()
    traversal_errors: list[OSError] = []
    for raw in roots:
        candidate = raw if raw.is_absolute() else workspace / raw
        candidate = candidate.resolve(strict=False)
        if candidate != workspace and workspace not in candidate.parents:
            raise AuditError(f"audit target is outside the workspace: {raw}")
        if not candidate.exists():
            raise AuditError(f"audit target does not exist: {raw}")
        if _is_link(candidate):
            raise AuditError(f"audit target is a link or junction: {raw}")
        if candidate.is_file():
            if _excluded(candidate.parent, workspace, excludes):
                classification = classify_file(candidate, workspace)
                raise NonCodeTargetError(candidate, classification)
            classification = classify_file(candidate, workspace)
            if not classification.is_code:
                raise NonCodeTargetError(candidate, classification)
            found.add(candidate)
            continue
        if _excluded(candidate, workspace, excludes) and candidate != workspace:
            continue
        for current_raw, directories, filenames in os.walk(
            candidate, topdown=True, onerror=traversal_errors.append, followlinks=False,
        ):
            current = Path(current_raw)
            directories[:] = [
                name
                for name in sorted(directories, key=lambda value: (value.casefold(), value))
                if not _is_link(current / name) and not _excluded(current / name, workspace, excludes)
            ]
            for name in sorted(filenames, key=lambda value: (value.casefold(), value)):
                path = current / name
                classification = classify_file(path, workspace)
                if classification.is_code:
                    found.add(path)
                elif classification_summary is not None:
                    classification_summary[classification.reason] = (
                        classification_summary.get(classification.reason, 0) + 1
                    )
    if traversal_errors:
        raise AuditError("incomplete repository traversal: " + "; ".join(map(str, traversal_errors[:5])))
    return tuple(sorted(found, key=lambda path: (path.relative_to(workspace).as_posix().casefold(), path.as_posix())))


def _python_lines(text: str, path: Path) -> tuple[set[int], set[int]]:
    docstrings: list[tuple[int, int]] = []
    try:
        tree = ast.parse(text, filename=str(path))
    except SyntaxError:
        tree = None
    if tree is not None:
        for node in ast.walk(tree):
            body = getattr(node, "body", None)
            if not isinstance(body, list) or not body or not isinstance(body[0], ast.Expr):
                continue
            value = body[0].value
            if isinstance(value, ast.Constant) and isinstance(value.value, str):
                docstrings.append((body[0].lineno, body[0].end_lineno or body[0].lineno))
    comments: set[int] = set()
    code: set[int] = set()
    source_lines = text.splitlines()
    ignored = {tokenize.ENCODING, tokenize.ENDMARKER, tokenize.INDENT, tokenize.DEDENT, tokenize.NEWLINE, tokenize.NL}
    try:
        tokens = tokenize.generate_tokens(io.StringIO(text).readline)
        for token in tokens:
            token_lines = set(range(token.start[0], token.end[0] + 1))
            if token.type == tokenize.COMMENT:
                comments.update(token_lines)
                continue
            in_docstring = token.type == tokenize.STRING and any(
                start <= token.start[0] and token.end[0] <= end for start, end in docstrings
            )
            if in_docstring:
                comments.update(token_lines)
            elif token.type not in ignored:
                code.update(number for number in token_lines if number <= len(source_lines) and source_lines[number - 1].strip())
    except (IndentationError, tokenize.TokenError):
        return _delimited_lines(text, "#", None)
    return comments, code


def _delimited_lines(text: str, line_comment: str, block_comment: tuple[str, str] | None) -> tuple[set[int], set[int]]:
    comments: set[int] = set()
    code: set[int] = set()
    in_block = False
    quote: str | None = None
    escaped = False
    for number, line in enumerate(text.splitlines(), 1):
        if in_block:
            comments.add(number)
        if quote and line.strip():
            code.add(number)
        index = 0
        while index < len(line):
            if in_block:
                end = line.find(block_comment[1], index) if block_comment else -1
                if end < 0:
                    break
                in_block, index = False, end + len(block_comment[1])
                continue
            character = line[index]
            if quote:
                code.add(number)
                if escaped:
                    escaped = False
                elif character == "\\":
                    escaped = True
                elif character == quote:
                    quote = None
                index += 1
                continue
            if line.startswith(line_comment, index):
                comments.add(number)
                break
            if block_comment and line.startswith(block_comment[0], index):
                comments.add(number)
                in_block, index = True, index + len(block_comment[0])
                continue
            if character in {"'", '"', "`"}:
                quote = character
                code.add(number)
            elif not character.isspace():
                code.add(number)
            index += 1
    return comments, code


def _batch_lines(text: str) -> tuple[set[int], set[int]]:
    comments: set[int] = set()
    code: set[int] = set()
    for number, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if stripped.casefold() == "rem" or stripped.casefold().startswith(("rem ", "::")):
            comments.add(number)
        elif stripped:
            code.add(number)
    return comments, code


def _classify(text: str, path: Path) -> tuple[set[int], set[int]]:
    suffix = path.suffix.casefold()
    if suffix in {".py", ".pyi", ".pyw"}:
        return _python_lines(text, path)
    if suffix in {".bat", ".cmd"}:
        return _batch_lines(text)
    if suffix == ".sql":
        return _delimited_lines(text, "--", ("/*", "*/"))
    if suffix in {".sh", ".rb", ".r", ".pl", ".pm", ".tcl", ".ps1", ".psd1", ".psm1", ".dockerfile"} or path.name.casefold() in CODE_NAMES:
        block = ("<#", "#>") if suffix in {".ps1", ".psd1", ".psm1"} else None
        return _delimited_lines(text, "#", block)
    if suffix == ".lua":
        return _delimited_lines(text, "--", ("--[[", "]]"))
    return _delimited_lines(text, "//", ("/*", "*/"))


def project_code_bytes(raw: bytes, path: Path) -> tuple[CodeLine, ...]:
    """Project raw source bytes with line hashes bound to bytes, not replacement text."""

    raw_lines = raw.splitlines()
    text_lines = tuple(line.decode("utf-8", errors="replace") for line in raw_lines)
    text = "\n".join(text_lines)
    comments, code = _classify(text, path)
    return tuple(
        CodeLine(
            number=number,
            text=text_lines[number - 1],
            sha256=hashlib.sha256(raw_line).hexdigest(),
            character_count=len(text_lines[number - 1]),
            blank=not text_lines[number - 1].strip(),
            comment_or_docstring=(
                bool(text_lines[number - 1].strip()) and number in comments and number not in code
            ),
            code=bool(text_lines[number - 1].strip()) and number in code,
        )
        for number, raw_line in enumerate(raw_lines, 1)
    )


def project_code_file(path: Path) -> tuple[CodeLine, ...]:
    """Project a source file into deterministic hashes and disjoint line flags."""

    try:
        return project_code_bytes(path.read_bytes(), path)
    except OSError as error:
        raise AuditError(f"cannot read code file {path}: {error}") from error


def measure_code_file(path: Path) -> LineMetrics:
    """Count total, comment/docstring-only, and code-bearing physical lines."""

    lines = project_code_file(path)
    return LineMetrics(
        len(lines),
        sum(line.comment_or_docstring for line in lines),
        sum(line.code for line in lines),
    )


def audit_file(path: Path, *, devroot: Path, checked_at: str) -> AuditedFile:
    """Read and project one code file with a `$DEVROOT`-relative directory identity."""

    try:
        raw = path.read_bytes()
        relative = path.resolve(strict=True).relative_to(devroot.resolve(strict=True))
    except (OSError, ValueError) as error:
        raise AuditError(f"cannot audit {path} beneath DEVROOT {devroot}: {error}") from error
    lines = project_code_bytes(raw, path)
    return AuditedFile(
        absolute_path=path,
        directory_path=relative.parent.as_posix() if relative.parent != Path(".") else "",
        filename=relative.name,
        total_line_count=len(lines),
        comment_docstring_line_count=sum(line.comment_or_docstring for line in lines),
        code_line_count=sum(line.code for line in lines),
        content_sha256=hashlib.sha256(raw).hexdigest(),
        metrics_version=METRICS_VERSION,
        last_checked=checked_at,
        lines=lines,
    )
