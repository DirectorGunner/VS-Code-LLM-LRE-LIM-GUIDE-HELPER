"""Deterministic ARC-043, ARC-059, and ARC-060 checks."""

from __future__ import annotations

import ast
import builtins
import hashlib
import json
import re
import symtable
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable

from ..code_line_audit_scan import AuditedFile, AuditLimits
from .tokens import TOKEN_LIMIT


COMMENT_TARGET = 1_000
COMMENT_MAXIMUM = 1_600
NAME_TARGET = 32
NAME_MAXIMUM = 64
PATH_TARGET = 100
PATH_MAXIMUM = 160
DEPTH_TARGET = 4
DEPTH_MAXIMUM = 6

_POSITIONAL = (
    re.compile(r"^(?:part|fragment)[_-]?\d+$", re.I),
    re.compile(r"(?:^|[\s_-])parts?$", re.I),
    re.compile(r"(?:^|[_-])(?:first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth)$", re.I),
    re.compile(r"(?:^|[_-])\d+$"),
)
_RULE_ID = re.compile(r"^(?:arc|uix|q|c|w|sk|d|r|t|b|e|y|k)\d+(?:[-_]\d+)?$", re.I)


@dataclass(frozen=True)
class AuditFinding:
    """One source-text-free deterministic or advisory finding."""

    finding_id: str
    finding_type: str
    arc_id: str
    severity: str
    path: str
    line: int | None
    observed: int | str | None
    limit: int | str | None
    message: str
    content_identity: str


def make_finding(
    finding_type: str,
    arc_id: str,
    severity: str,
    path: str,
    line: int | None,
    observed: int | str | None,
    limit: int | str | None,
    message: str,
    content_identity: str,
) -> AuditFinding:
    identity = json.dumps(
        [finding_type, arc_id, severity, path, line, observed, limit, content_identity],
        separators=(",", ":"),
        ensure_ascii=True,
    )
    return AuditFinding(
        hashlib.sha256(identity.encode("utf-8")).hexdigest(),
        finding_type,
        arc_id,
        severity,
        path,
        line,
        observed,
        limit,
        message,
        content_identity,
    )


def _threshold(
    findings: list[AuditFinding],
    *,
    finding_type: str,
    arc_id: str,
    path: str,
    line: int | None,
    observed: int,
    target: int,
    maximum: int,
    target_inclusive: bool,
    content_identity: str,
    label: str,
) -> None:
    must = observed >= maximum if target_inclusive else observed > maximum
    should = observed >= target if target_inclusive else observed > target
    if must:
        findings.append(make_finding(
            finding_type, arc_id, "MUST", path, line, observed, maximum,
            f"{label} is {observed}; MUST limit is {maximum}", content_identity,
        ))
    elif should:
        findings.append(make_finding(
            finding_type, arc_id, "SHOULD", path, line, observed, target,
            f"{label} is {observed}; SHOULD target is {target}", content_identity,
        ))


def _positional_name(name: str) -> bool:
    stem = Path(name).stem
    return not _RULE_ID.fullmatch(stem) and any(pattern.search(stem) for pattern in _POSITIONAL)


def _assigned_names(tree: ast.Module) -> tuple[set[str], bool, bool]:
    names: set[str] = set()
    star_import = False
    dynamic_injection = False
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, ast.Import):
            names.update(alias.asname or alias.name.split(".", 1)[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if any(alias.name == "*" for alias in node.names):
                star_import = True
            names.update(alias.asname or alias.name for alias in node.names if alias.name != "*")
        elif isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Param)):
            names.add(node.id)
        elif isinstance(node, ast.Call):
            function = node.func
            if isinstance(function, ast.Name) and function.id in {"exec", "eval"}:
                dynamic_injection = True
            if (
                isinstance(function, ast.Attribute)
                and function.attr in {"update", "setdefault"}
                and isinstance(function.value, ast.Call)
                and isinstance(function.value.func, ast.Name)
                and function.value.func.id == "globals"
            ):
                dynamic_injection = True
        elif (
            isinstance(node, ast.Subscript)
            and isinstance(node.ctx, ast.Store)
            and isinstance(node.value, ast.Call)
            and isinstance(node.value.func, ast.Name)
            and node.value.func.id == "globals"
        ):
            dynamic_injection = True
    return names, star_import, dynamic_injection


def _global_references(table: symtable.SymbolTable) -> set[str]:
    names = {
        symbol.get_name()
        for symbol in table.get_symbols()
        if symbol.is_referenced() and symbol.is_global()
    }
    for child in table.get_children():
        names.update(_global_references(child))
    return names


def _python_findings(record: AuditedFile, relative: str) -> list[AuditFinding]:
    try:
        text = record.absolute_path.read_text(encoding="utf-8")
        tree = ast.parse(text, filename=relative)
        table = symtable.symtable(text, relative, "exec")
    except (OSError, UnicodeError, SyntaxError) as error:
        return [make_finding(
            "module-independence", "ARC-059", "MUST", relative, None, "parse-failed", None,
            f"Python module cannot be statically validated: {error}", record.content_sha256,
        )]
    assigned, star_import, dynamic = _assigned_names(tree)
    findings: list[AuditFinding] = []
    if star_import:
        findings.append(make_finding(
            "module-independence", "ARC-059", "MUST", relative, None, "star-import", None,
            "Python module uses a star import and is not statically independent", record.content_sha256,
        ))
    if dynamic:
        findings.append(make_finding(
            "module-independence", "ARC-059", "MUST", relative, None, "dynamic-globals", None,
            "Python module uses runtime global injection or dynamic execution", record.content_sha256,
        ))
    allowed = assigned | set(dir(builtins)) | {
        "__annotations__", "__builtins__", "__doc__", "__file__", "__loader__", "__name__",
        "__package__", "__spec__",
    }
    unresolved = sorted(_global_references(table) - allowed)
    for name in unresolved:
        findings.append(make_finding(
            "module-independence", "ARC-059", "MUST", relative, None, name, None,
            f"Python module references unresolved external global {name!r}", record.content_sha256,
        ))
    return findings


def evaluate_record(
    record: AuditedFile,
    *,
    workspace: Path,
    limits: AuditLimits,
    token_count: int,
) -> tuple[AuditFinding, ...]:
    """Evaluate one record without importing or executing it."""

    relative = record.absolute_path.relative_to(workspace).as_posix()
    findings: list[AuditFinding] = []
    _threshold(
        findings, finding_type="code-line-count", arc_id="ARC-043", path=relative, line=None,
        observed=record.code_line_count, target=limits.target_lines, maximum=limits.maximum_lines,
        target_inclusive=True, content_identity=record.content_sha256, label="code-line count",
    )
    _threshold(
        findings, finding_type="comment-docstring-line-count", arc_id="ARC-043",
        path=relative, line=None, observed=record.comment_docstring_line_count,
        target=COMMENT_TARGET, maximum=COMMENT_MAXIMUM, target_inclusive=True,
        content_identity=record.content_sha256, label="comment/docstring-only line count",
    )
    for line in record.lines:
        if line.blank:
            continue
        _threshold(
            findings, finding_type="line-character-count", arc_id="ARC-043",
            path=relative, line=line.number, observed=line.character_count,
            target=limits.target_characters, maximum=limits.maximum_characters,
            target_inclusive=False, content_identity=line.sha256, label="line character count",
        )
    if token_count > TOKEN_LIMIT:
        findings.append(make_finding(
            "whole-file-token-count", "ARC-043", "MUST", relative, None, token_count,
            TOKEN_LIMIT, f"whole-file token count is {token_count}; MUST limit is {TOKEN_LIMIT}",
            record.content_sha256,
        ))

    _threshold(
        findings, finding_type="file-name-length", arc_id="ARC-060", path=relative, line=None,
        observed=len(record.absolute_path.name), target=NAME_TARGET, maximum=NAME_MAXIMUM,
        target_inclusive=False, content_identity=record.content_sha256, label="file-name length",
    )
    path_identity = hashlib.sha256(relative.encode("utf-8")).hexdigest()
    _threshold(
        findings, finding_type="repository-path-length", arc_id="ARC-060", path=relative,
        line=None, observed=len(relative), target=PATH_TARGET, maximum=PATH_MAXIMUM,
        target_inclusive=False, content_identity=path_identity, label="repository path length",
    )
    depth = len(record.absolute_path.relative_to(workspace).parent.parts)
    _threshold(
        findings, finding_type="repository-path-depth", arc_id="ARC-060", path=relative,
        line=None, observed=depth, target=DEPTH_TARGET, maximum=DEPTH_MAXIMUM,
        target_inclusive=False, content_identity=path_identity, label="repository path depth",
    )
    if _positional_name(record.absolute_path.name):
        findings.append(make_finding(
            "positional-name", "ARC-059", "MUST", relative, None,
            record.absolute_path.name, None, "file name encodes assembly or execution position",
            path_identity,
        ))
    directory_parts = record.absolute_path.relative_to(workspace).parent.parts
    for index, part in enumerate(directory_parts, 1):
        directory_path = "/".join(directory_parts[:index])
        directory_identity = hashlib.sha256(directory_path.encode("utf-8")).hexdigest()
        _threshold(
            findings, finding_type="directory-name-length", arc_id="ARC-060", path=directory_path,
            line=None, observed=len(part), target=NAME_TARGET, maximum=NAME_MAXIMUM,
            target_inclusive=False, content_identity=directory_identity, label="directory-name length",
        )
        if _positional_name(part):
            findings.append(make_finding(
                "positional-name", "ARC-059", "MUST", directory_path, None, part, None,
                "directory name encodes assembly or execution position", directory_identity,
            ))
    if record.absolute_path.suffix.casefold() in {".py", ".pyi", ".pyw"}:
        findings.extend(_python_findings(record, relative))
    return tuple(findings)


def evaluate_records(
    records: Iterable[AuditedFile],
    *,
    workspace: Path,
    limits: AuditLimits,
    token_counter: Callable[[Path], int],
) -> tuple[tuple[AuditFinding, ...], dict[str, int]]:
    """Evaluate records and de-duplicate shared directory findings by stable id."""

    record_rows = tuple(records)
    by_id: dict[str, AuditFinding] = {}
    token_metrics: dict[str, int] = {}
    for record in record_rows:
        relative = record.absolute_path.relative_to(workspace).as_posix()
        token_count = token_counter(record.absolute_path)
        token_metrics[relative] = token_count
        for finding in evaluate_record(
            record, workspace=workspace, limits=limits, token_count=token_count,
        ):
            by_id.setdefault(finding.finding_id, finding)
    from .typescript import compiler_findings

    for finding in compiler_findings(record_rows, workspace=workspace):
        by_id.setdefault(finding.finding_id, finding)
    findings = tuple(sorted(
        by_id.values(),
        key=lambda item: (item.finding_type, item.path.casefold(), item.path, item.line or 0, item.finding_id),
    ))
    return findings, token_metrics


__all__ = ["AuditFinding", "evaluate_record", "evaluate_records", "make_finding"]
