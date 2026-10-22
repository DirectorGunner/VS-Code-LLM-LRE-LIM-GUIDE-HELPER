"""Repository-configured TypeScript and checked-JavaScript independence checks."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
from collections import defaultdict
from pathlib import Path
from typing import Iterable

from kaizen_components.language_text import word
from kaizen_components.paths import shown_error
from kaizen_components.verify.code_line_audit_scan import AuditedFile
from kaizen_components.verify.code_audit.checks import AuditFinding
from kaizen_components.verify.code_audit.checks import make_finding


_SCRIPT_SUFFIXES = frozenset({".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs"})
_ERROR = re.compile(r"^(.*)\((\d+),(\d+)\): error (TS\d+): (.*)$")
_MISSING_MODULE = re.compile(r"Cannot find module '([^']+)'")
_NO_INPUTS = "error TS18003:"
_DEPENDENCY_FIELDS = ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies")


def _compiler(workspace: Path) -> Path | None:
    candidates = (
        workspace / "node_modules" / ".bin" / "tsc.cmd",
        workspace / "node_modules" / ".bin" / "tsc",
        workspace / "vscode_ext" / "node_modules" / ".bin" / "tsc.cmd",
        workspace / "vscode_ext" / "node_modules" / ".bin" / "tsc",
    )
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    located = shutil.which("tsc")
    return None if located is None else Path(located)


def _configuration(path: Path, workspace: Path) -> Path | None:
    for parent in (path.parent, *path.parents):
        if parent != workspace and workspace not in parent.parents:
            break
        for name in ("tsconfig.json", "jsconfig.json"):
            candidate = parent / name
            if candidate.is_file():
                return candidate
        if parent == workspace:
            break
    return None


def _identity(records: Iterable[AuditedFile]) -> str:
    value = "\n".join(sorted(record.content_sha256 for record in records))
    return hashlib.sha256(value.encode("ascii")).hexdigest()


def _package_name(specifier: str) -> str:
    parts = specifier.split("/")
    return "/".join(parts[:2]) if specifier.startswith("@") else parts[0]


def _declared_dependencies(config: Path) -> frozenset[str]:
    package = config.parent / "package.json"
    try:
        value = json.loads(package.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return frozenset()
    if not isinstance(value, dict):
        return frozenset()
    dependencies: set[str] = set()
    for field in _DEPENDENCY_FIELDS:
        entries = value.get(field)
        if isinstance(entries, dict):
            dependencies.update(key for key in entries if isinstance(key, str) and key)
    return frozenset(dependencies)


def _dependency_installed(config: Path, dependency: str) -> bool:
    return (config.parent / "node_modules" / Path(*dependency.split("/")) / "package.json").is_file()


def _node_type_root(workspace: Path, config: Path | None = None) -> Path | None:
    candidates = []
    if config is not None:
        candidates.append(config.parent / "node_modules" / "@types")
    candidates.extend((
        workspace / "node_modules" / "@types",
        workspace / "vscode_ext" / "node_modules" / "@types",
    ))
    return next((candidate for candidate in candidates if (candidate / "node").is_dir()), None)


def _uses_node_api(records: Iterable[AuditedFile]) -> bool:
    for record in records:
        try:
            source = record.absolute_path.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            continue
        if "node:" in source:
            return True
    return False


def _run(command: list[str], workspace: Path) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            command,
            cwd=str(workspace),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
            shell=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        return subprocess.CompletedProcess(command, 127, "", shown_error(error))


def _result_findings(
    result: subprocess.CompletedProcess[str],
    *,
    records: tuple[AuditedFile, ...],
    workspace: Path,
    label: str,
    allowed_missing_modules: frozenset[str] = frozenset(),
) -> tuple[AuditFinding, ...]:
    if result.returncode == 0:
        return ()
    by_path = {
        record.absolute_path.resolve(strict=False): record
        for record in records
    }
    findings: list[AuditFinding] = []
    selected_error_seen = False
    for raw in (result.stdout + "\n" + result.stderr).splitlines():
        match = _ERROR.match(raw.strip())
        if not match:
            continue
        source = Path(match.group(1))
        source = source if source.is_absolute() else workspace / source
        record = by_path.get(source.resolve(strict=False))
        if record is None:
            continue
        selected_error_seen = True
        code = match.group(4)
        message = match.group(5)
        missing = _MISSING_MODULE.search(message) if code == "TS2307" else None
        if missing is not None and _package_name(missing.group(1)) in allowed_missing_modules:
            continue
        relative = record.absolute_path.relative_to(workspace).as_posix()
        findings.append(make_finding(
            "module-independence",
            "MUST",
            relative,
            int(match.group(2)),
            code,
            None,
            f"{code}: {message[:400]}",
            record.content_sha256,
        ))
    if findings:
        return tuple(findings)
    if selected_error_seen:
        return ()
    first = records[0]
    relative = first.absolute_path.relative_to(workspace).as_posix()
    message = (result.stdout or result.stderr or "compiler returned nonzero").strip()
    return (make_finding(
        "module-independence",
        "MUST",
        relative,
        None,
        f"tsc-exit-{result.returncode}",
        None,
        f"{label} compiler check failed: {message[:400]}",
        _identity(records),
    ),)


def compiler_findings(
    records: Iterable[AuditedFile],
    *,
    workspace: Path,
) -> tuple[AuditFinding, ...]:
    """Run each owning compiler configuration once and check unconfigured root scripts explicitly."""

    scripts = tuple(
        record
        for record in records
        if record.absolute_path.suffix.casefold() in _SCRIPT_SUFFIXES
    )
    if not scripts:
        return ()
    compiler = _compiler(workspace)
    if compiler is None:
        return tuple(
            make_finding(
                "module-independence",
                "MUST",
                record.absolute_path.relative_to(workspace).as_posix(),
                None,
                "tsc-unavailable",
                None,
                "TypeScript compiler is unavailable for the required static module check",
                record.content_sha256,
            )
            for record in scripts
        )
    configured: dict[Path, list[AuditedFile]] = defaultdict(list)
    unconfigured: list[AuditedFile] = []
    for record in scripts:
        config = _configuration(record.absolute_path, workspace)
        if config is None:
            unconfigured.append(record)
        else:
            configured[config].append(record)
    findings: list[AuditFinding] = []
    for config, group in sorted(configured.items(), key=lambda item: item[0].as_posix()):
        selected = tuple(group)
        dependencies = _declared_dependencies(config)
        command = [
            str(compiler),
            "--project",
            str(config),
            "--noEmit",
            "--pretty",
            "false",
        ]
        runtime_dependencies = {
            dependency
            for dependency in dependencies
            if dependency != "typescript" and not dependency.startswith("@types/")
        }
        if any(not _dependency_installed(config, dependency) for dependency in runtime_dependencies):
            command.extend(("--noImplicitAny", "false"))
        node_types = _node_type_root(workspace, config)
        if "@types/node" in dependencies and node_types is not None:
            command.extend(("--types", "node", "--typeRoots", str(node_types)))
        command.extend(("--incremental", "false"))
        result = _run(command, workspace)
        if _NO_INPUTS in result.stdout + result.stderr:
            # A configuration whose include matches none of its files checks none of them, so the fallback does.
            unconfigured.extend(selected)
            continue
        findings.extend(_result_findings(
            result,
            records=selected,
            workspace=workspace,
            label=config.relative_to(workspace).as_posix(),
            allowed_missing_modules=dependencies,
        ))
    if unconfigured:
        selected = tuple(unconfigured)
        has_javascript = any(
            record.absolute_path.suffix.casefold() in {".js", ".jsx", ".mjs", ".cjs"}
            for record in selected
        )
        command = [
            str(compiler),
            "--noEmit",
            "--pretty",
            "false",
            "--incremental",
            "false",
            "--target",
            "ES2022",
            "--module",
            "NodeNext",
            "--moduleResolution",
            "NodeNext",
            "--allowImportingTsExtensions",
        ]
        if has_javascript:
            command.extend(("--allowJs", "--checkJs"))
        node_types = _node_type_root(workspace)
        if _uses_node_api(selected) and node_types is not None:
            command.extend(("--types", "node", "--typeRoots", str(node_types)))
        command.extend(str(record.absolute_path) for record in selected)
        result = _run(command, workspace)
        findings.extend(_result_findings(
            result,
            records=selected,
            workspace=workspace,
            label=word('runtime.verify.code_audit.answer.checked_js_fallback'),
        ))
    return tuple(findings)


__all__ = ["compiler_findings"]
