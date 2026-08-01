"""Portable lowercase path enforcement for newly inventoried Q11 locations."""

from __future__ import annotations

from pathlib import PurePosixPath
import re
from typing import Any

from .code_line_audit_scan import AuditedFile, AuditError


_PORTABLE_COMPONENT = re.compile(r"^[A-Za-z0-9._+-]+$")
_WINDOWS_RESERVED = frozenset({
    "con", "prn", "aux", "nul",
    *(f"com{number}" for number in range(1, 10)),
    *(f"lpt{number}" for number in range(1, 10)),
})
_CASE_SENSITIVE_FILE_SUFFIXES = frozenset({
    ".cs", ".fs", ".fsx", ".java", ".kt", ".kts", ".swift", ".vb",
})
_CANONICAL_FILENAMES = frozenset({"CMakeLists.txt", "Dockerfile", "Makefile"})
_CANONICAL_DIRECTORIES = frozenset({"App_Code", "App_Start", "META-INF", "Properties", "WEB-INF"})


def _validate_component(name: str, *, kind: str, lowercase: bool) -> None:
    base = name.split(".", 1)[0].casefold()
    if (
        not name
        or name in {".", ".."}
        or name.rstrip(" .") != name
        or not _PORTABLE_COMPONENT.fullmatch(name)
        or base in _WINDOWS_RESERVED
    ):
        raise AuditError(f"non-portable {kind} name: {name!r}")
    if not lowercase or name == name.lower():
        return
    canonical = (
        name in (_CANONICAL_FILENAMES if kind == "file" else _CANONICAL_DIRECTORIES)
        or (kind == "file" and PurePosixPath(name).suffix.casefold() in _CASE_SENSITIVE_FILE_SUFFIXES)
    )
    if not canonical:
        raise AuditError(
            f"new ordinary {kind} names must use portable lowercase ASCII: {name!r}"
        )


def validate_new_locations(
    conn: Any,
    *,
    records: tuple[AuditedFile, ...],
    old_files: list[Any],
    matches: dict[int, AuditedFile],
    existing_directories: set[str],
) -> None:
    """Accept baseline case debt, then enforce portable lowercase on new ordinary locations."""

    initialized = bool(old_files) or bool(conn.execute(
        "SELECT EXISTS(SELECT 1 FROM verification_code_file_history) "
        "OR EXISTS(SELECT 1 FROM verification_code_file_location_history)"
    ).fetchone()[0])
    old_by_record = {record.devroot_relative_file.casefold(): old for old, record in (
        (old, matches[old.file_id]) for old in old_files if old.file_id in matches
    )}
    for record in records:
        old = old_by_record.get(record.devroot_relative_file.casefold())
        if old is None or old.filename != record.filename:
            _validate_component(record.filename, kind="file", lowercase=initialized)
        prefix: list[str] = []
        for component in record.directory_path.split("/"):
            prefix.append(component)
            if "/".join(prefix).casefold() not in existing_directories:
                _validate_component(component, kind="directory", lowercase=initialized)
