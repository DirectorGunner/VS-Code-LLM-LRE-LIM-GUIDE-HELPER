"""Pyrefly type checks of the Python files a lint audits."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Iterable

from kaizen_components.paths import shown_error
from kaizen_components.verify.code_line_audit_scan import AuditedFile
from kaizen_components.verify.code_audit.checks import AuditFinding
from kaizen_components.verify.code_audit.checks import make_finding


_PYTHON_SUFFIXES = frozenset({".py", ".pyi", ".pyw"})
# Windows refuses a command line longer than 32,767 characters, so files go to Pyrefly in calls below this.
_COMMAND_BOUND = 30000
_FLAGS = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0


def _checker() -> Path | None:
    beside = Path(sys.executable).parent / ("pyrefly.exe" if os.name == "nt" else "pyrefly")
    if beside.is_file():
        return beside
    located = shutil.which("pyrefly")
    return None if located is None else Path(located)


def _import_roots(workspace: Path, relative: str) -> tuple[str, str]:
    """The folder of the file and the folder its outermost package sits in."""

    folder = Path(relative).parent
    root = folder
    while root != root.parent and (workspace / root / "__init__.py").is_file():
        root = root.parent
    return folder.as_posix(), root.as_posix()


def _command(checker: Path, relatives: list[str], folders: Iterable[str]) -> list[str]:
    command = [str(checker), "check", *relatives, "--python-interpreter-path", sys.executable, "--search-path", "."]
    for folder in folders:
        command.extend(("--search-path", folder))
    command.extend(("--output-format", "json"))
    return command


def _cost(relative: str, folders: Iterable[str]) -> int:
    arguments = [relative, *(argument for folder in folders for argument in ("--search-path", folder))]
    return sum(len(subprocess.list2cmdline([argument])) + 1 for argument in arguments)


def _calls(checker: Path, workspace: Path, relatives: list[str]) -> list[list[str]]:
    # A script started by path imports its siblings by bare name, and a package module imports from the folder its
    # package sits in, so both folders of each file are search paths.
    base = len(subprocess.list2cmdline(_command(checker, [], ())))
    calls: list[list[str]] = []
    current: list[str] = []
    folders: dict[str, None] = {}
    length = base
    for relative in relatives:
        roots = [folder for folder in dict.fromkeys(_import_roots(workspace, relative)) if folder != "."]
        cost = _cost(relative, (folder for folder in roots if folder not in folders))
        if current and length + cost > _COMMAND_BOUND:
            calls.append(_command(checker, current, folders))
            current, folders, length = [], {}, base
            cost = _cost(relative, roots)
        current.append(relative)
        folders.update(dict.fromkeys(roots))
        length += cost
    if current:
        calls.append(_command(checker, current, folders))
    return calls


def _run(command: list[str], workspace: Path) -> tuple[list[dict], str | None]:
    try:
        result = subprocess.run(
            command,
            cwd=str(workspace),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=300,
            shell=False,
            creationflags=_FLAGS,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        return [], shown_error(error)
    try:
        errors = json.loads(result.stdout)["errors"]
    except (ValueError, KeyError, TypeError):
        return [], f"exit {result.returncode}: {(result.stderr or result.stdout).strip()[:400]}"
    return [error for error in errors if isinstance(error, dict)], None


def python_findings(
    records: Iterable[AuditedFile],
    *,
    workspace: Path,
) -> tuple[AuditFinding, ...]:
    """Run Pyrefly over the Python records and return each error it reports as a finding."""

    selected = {
        record.absolute_path.relative_to(workspace).as_posix(): record
        for record in records
        if record.absolute_path.suffix.casefold() in _PYTHON_SUFFIXES
    }
    if not selected:
        return ()
    checker = _checker()
    if checker is None:
        return tuple(
            make_finding(
                "module-independence",
                "MUST",
                relative,
                None,
                "pyrefly-unavailable",
                None,
                "Pyrefly is unavailable for the required Python type check",
                record.content_sha256,
            )
            for relative, record in selected.items()
        )
    located = {(workspace / relative).resolve(strict=False): relative for relative in selected}
    findings: list[AuditFinding] = []
    for command in _calls(checker, workspace, sorted(selected)):
        errors, failure = _run(command, workspace)
        if failure is not None:
            first = selected[command[2]]
            findings.append(make_finding(
                "module-independence",
                "MUST",
                command[2],
                None,
                "pyrefly-failed",
                None,
                f"Pyrefly check failed: {failure}",
                first.content_sha256,
            ))
            continue
        for error in errors:
            if error.get("severity") != "error":
                continue
            relative = located.get((workspace / str(error.get("path", ""))).resolve(strict=False))
            if relative is None:
                continue
            record = selected[relative]
            kind = str(error.get("name", "error"))
            line = error.get("line")
            findings.append(make_finding(
                "module-independence",
                "MUST",
                relative,
                line if isinstance(line, int) else None,
                kind,
                None,
                f"Pyrefly {kind}: {str(error.get('concise_description', ''))[:400]}",
                record.content_sha256,
            ))
    return tuple(findings)


__all__ = ["python_findings"]
