"""Authored-code discovery and deterministic physical-line metrics."""

from __future__ import annotations

from kaizen_components import message_display as display

from kaizen_components.language_text import word
from kaizen_components.paths import shown_error, shown_path
import ast
import hashlib
import io
import os
import tokenize
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from kaizen_components.code_classification import EXCLUDED_DIRECTORIES
from kaizen_components.code_classification import SOURCE_NAMES
from kaizen_components.code_classification import SOURCE_SUFFIXES
from kaizen_components.code_classification import NonCodeTargetError
from kaizen_components.code_classification import classify_file
from kaizen_components.code_classification import data_folder_keys
from kaizen_components.code_classification import data_folder_of
from kaizen_components.code_classification import self_ignored

CODE_SUFFIXES = SOURCE_SUFFIXES
CODE_NAMES = SOURCE_NAMES
ALWAYS_EXCLUDED_NAMES = EXCLUDED_DIRECTORIES


class AuditError(RuntimeError):
    """Raised when a complete, trustworthy audit cannot be produced.

    The action travels with the error because one handler reports every one of them, and an
    operator told to name a different path after declaring a bad limit is being sent to fix
    something that is not wrong. Most refusals here are about the path, which is the default.
    """

    DEFAULT_ACTION = 'operation.verify.audit.default_action'
    DEFAULT_CODE = "DENIED_USAGE"

    def __init__(self, message: str, *, required_action: str = DEFAULT_ACTION,
                 code: str = DEFAULT_CODE) -> None:
        super().__init__(message)
        self.uses_default_action = required_action == self.DEFAULT_ACTION
        self.required_action = (word('operation.verify.audit.default_action')
                                if self.uses_default_action else required_action)
        self.code = code


@dataclass(frozen=True)
class AuditLimits:
    """The audit's numeric bounds and the declaration they were read from.

    Every field is required. A limit carrying a default here would be a second answer to a question
    configuration.toml already answers, and the default wins silently whenever the two disagree.
    """

    target_lines: int
    maximum_lines: int
    target_comment_docstring_lines: int
    maximum_comment_docstring_lines: int
    target_characters: int
    maximum_characters: int
    audit_token_limit: int
    target_name_code_points: int
    maximum_name_code_points: int
    target_path_code_points: int
    maximum_path_code_points: int
    target_path_depth: int
    maximum_path_depth: int
    source: str
    declared_values: str
    source_sha256: str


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
    """One code file projected into portable identity, metrics, hashes, and physical lines.

    ``lines`` is the projection every character-level bound reads; it is held for the duration of one
    audit and never stored. ``token_count`` is the one metric this projection cannot measure, because
    the fixed tokenizer is a large artifact the bounds reading only the file itself must not require:
    the audit attaches it after the token pass, and the inventory write refuses a record without it.
    """

    absolute_path: Path
    directory_path: str
    filename: str
    total_line_count: int
    comment_docstring_line_count: int
    code_line_count: int
    blank_line_count: int
    longest_line_characters: int
    content_sha256: str
    last_checked: str
    lines: tuple[CodeLine, ...]
    token_count: int | None = None

    @property
    def relative_file(self) -> str:
        return f"{self.directory_path}/{self.filename}" if self.directory_path else self.filename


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


def _excluded(path: Path, workspace: Path, additional: frozenset[str], folders: tuple[str, ...]) -> bool:
    relative = path.relative_to(workspace).as_posix()
    key = relative.casefold()
    return (
        data_folder_of(relative, folders) is not None
        or path.name.casefold() in ALWAYS_EXCLUDED_NAMES
        or self_ignored(path)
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
        raise display.exception(AuditError, 'core.verify.audit_errors.scan.workspace', path=display.capture(workspace))
    excludes = normalize_excludes(additional_excludes)
    folders = data_folder_keys(workspace)
    requested = tuple(targets)
    roots = requested or (workspace,)
    found: set[Path] = set()
    traversal_errors: list[OSError] = []
    for raw in roots:
        candidate = raw if raw.is_absolute() else workspace / raw
        candidate = candidate.resolve(strict=False)
        if candidate != workspace and workspace not in candidate.parents:
            raise display.exception(AuditError, 'core.verify.audit_errors.scan.outside', path=display.capture(raw))
        if not candidate.exists():
            raise display.exception(AuditError, 'core.verify.audit_errors.scan.missing', path=display.capture(raw))
        if _is_link(candidate):
            raise display.exception(AuditError, 'core.verify.audit_errors.scan.link', path=display.capture(raw))
        if candidate.is_file():
            if _excluded(candidate.parent, workspace, excludes, folders):
                classification = classify_file(candidate, workspace)
                raise NonCodeTargetError(candidate, classification)
            classification = classify_file(candidate, workspace)
            if not classification.is_code:
                raise NonCodeTargetError(candidate, classification)
            found.add(candidate)
            continue
        if _excluded(candidate, workspace, excludes, folders) and candidate != workspace:
            continue
        for current_raw, directories, filenames in os.walk(
            candidate, topdown=True, onerror=traversal_errors.append, followlinks=False,
        ):
            current = Path(current_raw)
            directories[:] = [
                name
                for name in sorted(directories, key=lambda value: (value.casefold(), value))
                if not _is_link(current / name) and not _excluded(current / name, workspace, excludes, folders)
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
        raise display.exception(AuditError, 'core.verify.audit_errors.scan.traversal', errors='; '.join(map(str, traversal_errors[:5])))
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
                assert block_comment is not None  # only a block opener sets in_block
                end = line.find(block_comment[1], index)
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
        raise AuditError(f"cannot read code file {shown_path(path)}: {shown_error(error)}") from error


def measure_code_file(path: Path) -> LineMetrics:
    """Count total, comment/docstring-only, and code-bearing physical lines."""

    lines = project_code_file(path)
    return LineMetrics(
        len(lines),
        sum(line.comment_or_docstring for line in lines),
        sum(line.code for line in lines),
    )


def audit_file(path: Path, *, workspace: Path, checked_at: str) -> AuditedFile:
    """Read and project one code file with a workspace-relative directory identity."""

    try:
        raw = path.read_bytes()
        relative = path.resolve(strict=True).relative_to(workspace.resolve(strict=True))
    except (OSError, ValueError) as error:
        raise display.exception(AuditError, 'core.verify.audit_errors.scan.read', path=display.capture(path), workspace=display.capture(workspace), error=display.capture(error)) from error
    lines = project_code_bytes(raw, path)
    return AuditedFile(
        absolute_path=path,
        directory_path=relative.parent.as_posix() if relative.parent != Path(".") else "",
        filename=relative.name,
        total_line_count=len(lines),
        comment_docstring_line_count=sum(line.comment_or_docstring for line in lines),
        code_line_count=sum(line.code for line in lines),
        blank_line_count=sum(line.blank for line in lines),
        longest_line_characters=max((line.character_count for line in lines), default=0),
        content_sha256=hashlib.sha256(raw).hexdigest(),
        last_checked=checked_at,
        lines=lines,
    )
