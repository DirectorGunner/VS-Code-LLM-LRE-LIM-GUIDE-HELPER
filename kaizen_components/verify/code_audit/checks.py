"""Deterministic KAI-202, KAI-205, and KAI-206 checks, and the family-independence check that keeps each family
folder of kaizen_components from importing another."""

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

from kaizen_components.language_text import word
from kaizen_components.paths import shown_error
from kaizen_components.verify.code_line_audit_scan import AuditedFile
from kaizen_components.verify.code_line_audit_scan import AuditLimits

_POSITIONAL = (
    re.compile(r"^(?:part|fragment)[_-]?\d+$", re.I),
    re.compile(r"(?:^|[\s_-])parts?$", re.I),
    re.compile(r"(?:^|[_-])(?:first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth)$", re.I),
    re.compile(r"(?:^|[_-])\d+$"),
)
_RULE_ID = re.compile(r"^(?:arc|uix|q|c|w|sk|d|r|t|b|e|y|k)\d+(?:[-_]\d+)?$", re.I)
# The code folder whose family folders are kept apart.
_CODE_ROOT = "kaizen_components"


@dataclass(frozen=True)
class AuditFinding:
    """One source-text-free deterministic or advisory finding."""

    finding_id: str
    finding_type: str
    severity: str
    path: str
    line: int | None
    observed: int | str | None
    limit: int | str | None
    message: str
    content_identity: str


def make_finding(
    finding_type: str,
    severity: str,
    path: str,
    line: int | None,
    observed: int | str | None,
    limit: int | str | None,
    message: str,
    content_identity: str,
) -> AuditFinding:
    identity = json.dumps(
        [finding_type, severity, path, line, observed, limit, content_identity],
        separators=(",", ":"),
        ensure_ascii=True,
    )
    return AuditFinding(
        hashlib.sha256(identity.encode("utf-8")).hexdigest(),
        finding_type,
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
            finding_type, "MUST", path, line, observed, maximum,
            f"{label} is {observed}; MUST limit is {maximum}", content_identity,
        ))
    elif should:
        findings.append(make_finding(
            finding_type, "SHOULD", path, line, observed, target,
            f"{label} is {observed}; SHOULD target is {target}", content_identity,
        ))


def _positional_name(name: str) -> bool:
    stem = Path(name).stem
    return not _RULE_ID.fullmatch(stem) and any(pattern.search(stem) for pattern in _POSITIONAL)


def _module_capture_names(tree: ast.Module) -> set[str]:
    """Collect global captures stored as strings rather than Name(Store) nodes."""

    names: set[str] = set()
    scopes: list[ast.AST] = [tree]
    while scopes:
        scope = scopes.pop()
        pending = [scope]
        nodes = []
        while pending:
            node = pending.pop()
            if node is not scope and isinstance(
                node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda),
            ):
                scopes.append(node)
                continue
            nodes.append(node)
            pending.extend(ast.iter_child_nodes(node))
        # Global declarations belong to this scope, never its nested functions or classes.
        declared = {name for node in nodes if isinstance(node, ast.Global) for name in node.names}
        for node in nodes:
            capture = None
            if isinstance(node, (ast.ExceptHandler, ast.MatchAs, ast.MatchStar)):
                capture = node.name
            elif isinstance(node, ast.MatchMapping):
                capture = node.rest
            if capture and (isinstance(scope, ast.Module) or capture in declared):
                names.add(capture)
    return names


def _assigned_names(tree: ast.Module) -> tuple[set[str], bool, bool]:
    names = _module_capture_names(tree)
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


def _imported_modules(node: ast.AST, package: list[str]) -> list[str]:
    """The dotted modules one import statement names, a relative import resolved against its package."""

    if isinstance(node, ast.Import):
        return [alias.name for alias in node.names]
    if not isinstance(node, ast.ImportFrom):
        return []
    base = package[:len(package) - node.level + 1] if node.level else []
    module = ".".join([*base, *(node.module.split(".") if node.module else [])])
    # Importing a name from a family's parent can only name the family itself as a submodule.
    if module == _CODE_ROOT:
        return [f"{module}.{alias.name}" for alias in node.names]
    return [module]


def _family_findings(tree: ast.Module, relative: str, identity: str) -> list[AuditFinding]:
    """Each import from one family folder of kaizen_components into another, absolute or relative, at any depth.

    The family folders are pools: what two of them need belongs in the shared top level, so a fault in one family
    never stops another's commands.
    """

    from kaizen_components.savmi.contract import FAMILIES

    parts = Path(relative).with_suffix("").parts
    if len(parts) < 3 or parts[0] != _CODE_ROOT or parts[1] not in FAMILIES:
        return []
    findings: list[AuditFinding] = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Import, ast.ImportFrom)):
            continue
        for target in _imported_modules(node, list(parts[:-1])):
            names = target.split(".")
            if len(names) > 1 and names[0] == _CODE_ROOT and names[1] in FAMILIES and names[1] != parts[1]:
                findings.append(make_finding(
                    "family-independence", "MUST", relative, node.lineno, target, None,
                    word("runtime.verify.code_audit.answer.family_import", family=parts[1], module=target,
                         other=names[1]), identity,
                ))
    return findings


def _python_findings(record: AuditedFile, relative: str) -> list[AuditFinding]:
    try:
        text = record.absolute_path.read_text(encoding="utf-8")
        tree = ast.parse(text, filename=relative)
        table = symtable.symtable(text, relative, "exec")
    except (OSError, UnicodeError, SyntaxError) as error:
        return [make_finding(
            "module-independence", "MUST", relative, None, "parse-failed", None,
            f"Python module cannot be statically validated: {shown_error(error)}", record.content_sha256,
        )]
    assigned, star_import, dynamic = _assigned_names(tree)
    findings: list[AuditFinding] = []
    if star_import:
        findings.append(make_finding(
            "module-independence", "MUST", relative, None, "star-import", None,
            "Python module uses a star import and is not statically independent", record.content_sha256,
        ))
    if dynamic:
        findings.append(make_finding(
            "module-independence", "MUST", relative, None, "dynamic-globals", None,
            "Python module uses runtime global injection or dynamic execution", record.content_sha256,
        ))
    allowed = assigned | set(dir(builtins)) | {
        "__annotations__", "__builtins__", "__doc__", "__file__", "__loader__", "__name__",
        "__package__", "__spec__",
    }
    unresolved = sorted(_global_references(table) - allowed)
    for name in unresolved:
        findings.append(make_finding(
            "module-independence", "MUST", relative, None, name, None,
            f"Python module references unresolved external global {name!r}", record.content_sha256,
        ))
    findings.extend(_family_findings(tree, relative, record.content_sha256))
    return findings


def evaluate_record(
    record: AuditedFile,
    *,
    workspace: Path,
    limits: AuditLimits,
    token_count: int | None,
) -> tuple[AuditFinding, ...]:
    """Evaluate one record without importing or executing it."""

    relative = record.absolute_path.relative_to(workspace).as_posix()
    findings: list[AuditFinding] = []
    _threshold(
        findings, finding_type="code-line-count", path=relative, line=None,
        observed=record.code_line_count, target=limits.target_lines, maximum=limits.maximum_lines,
        target_inclusive=True, content_identity=record.content_sha256, label=word('runtime.verify.code_audit.answer.code_line_count'),
    )
    _threshold(
        findings, finding_type="comment-docstring-line-count",
        path=relative, line=None, observed=record.comment_docstring_line_count,
        target=limits.target_comment_docstring_lines,
        maximum=limits.maximum_comment_docstring_lines,
        target_inclusive=True,
        content_identity=record.content_sha256, label=word('runtime.verify.code_audit.answer.comment_docstring_line_count'),
    )
    for line in record.lines:
        if line.blank:
            continue
        _threshold(
            findings, finding_type="line-character-count",
            path=relative, line=line.number, observed=line.character_count,
            target=limits.target_characters, maximum=limits.maximum_characters,
            target_inclusive=False, content_identity=line.sha256, label=word('runtime.verify.code_audit.answer.line_character_count'),
        )
    # None means the count was not requested, so the bound is skipped, never passed.
    if token_count is not None and token_count > limits.audit_token_limit:
        findings.append(make_finding(
            "whole-file-token-count", "MUST", relative, None, token_count,
            limits.audit_token_limit,
            f"whole-file token count is {token_count}; MUST limit is {limits.audit_token_limit}",
            record.content_sha256,
        ))

    _threshold(
        findings, finding_type="file-name-length", path=relative, line=None,
        observed=len(record.absolute_path.name), target=limits.target_name_code_points,
        maximum=limits.maximum_name_code_points,
        target_inclusive=False, content_identity=record.content_sha256, label=word('runtime.verify.code_audit.answer.file_name_length'),
    )
    path_identity = hashlib.sha256(relative.encode("utf-8")).hexdigest()
    _threshold(
        findings, finding_type="repository-path-length", path=relative,
        line=None, observed=len(relative), target=limits.target_path_code_points,
        maximum=limits.maximum_path_code_points,
        target_inclusive=False, content_identity=path_identity, label=word('runtime.verify.code_audit.answer.repository_path_length'),
    )
    depth = len(record.absolute_path.relative_to(workspace).parent.parts)
    _threshold(
        findings, finding_type="repository-path-depth", path=relative,
        line=None, observed=depth, target=limits.target_path_depth,
        maximum=limits.maximum_path_depth,
        target_inclusive=False, content_identity=path_identity, label=word('runtime.verify.code_audit.answer.repository_path_depth'),
    )
    if _positional_name(record.absolute_path.name):
        findings.append(make_finding(
            "positional-name", "MUST", relative, None,
            record.absolute_path.name, None, "file name encodes assembly or execution position",
            path_identity,
        ))
    directory_parts = record.absolute_path.relative_to(workspace).parent.parts
    for index, part in enumerate(directory_parts, 1):
        directory_path = "/".join(directory_parts[:index])
        directory_identity = hashlib.sha256(directory_path.encode("utf-8")).hexdigest()
        _threshold(
            findings, finding_type="directory-name-length", path=directory_path,
            line=None, observed=len(part), target=limits.target_name_code_points,
            maximum=limits.maximum_name_code_points,
            target_inclusive=False, content_identity=directory_identity, label=word('runtime.verify.code_audit.answer.directory_name_length'),
        )
        if _positional_name(part):
            findings.append(make_finding(
                "positional-name", "MUST", directory_path, None, part, None,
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
    token_counter: Callable[[Path], int] | None,
) -> tuple[tuple[AuditFinding, ...], dict[str, int]]:
    """Evaluate records and de-duplicate shared directory findings by stable id.

    ``token_counter`` may be None, which skips the whole-file token bound and leaves its
    metrics empty. Every other bound reads the file itself and is unaffected.
    """

    record_rows = tuple(records)
    by_id: dict[str, AuditFinding] = {}
    token_metrics: dict[str, int] = {}
    for record in record_rows:
        relative = record.absolute_path.relative_to(workspace).as_posix()
        token_count = None if token_counter is None else token_counter(record.absolute_path)
        if token_count is not None:
            token_metrics[relative] = token_count
        for finding in evaluate_record(
            record, workspace=workspace, limits=limits, token_count=token_count,
        ):
            by_id.setdefault(finding.finding_id, finding)
    from kaizen_components.verify.code_audit.pyrefly_check import python_findings
    from kaizen_components.verify.code_audit.typescript import compiler_findings

    for finding in (*compiler_findings(record_rows, workspace=workspace),
                    *python_findings(record_rows, workspace=workspace)):
        by_id.setdefault(finding.finding_id, finding)
    findings = tuple(sorted(
        by_id.values(),
        key=lambda item: (item.finding_type, item.path.casefold(), item.path, item.line or 0, item.finding_id),
    ))
    return findings, token_metrics


__all__ = ["AuditFinding", "evaluate_record", "evaluate_records", "make_finding"]
