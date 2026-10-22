"""Portable path enforcement for newly inventoried code audit locations."""

from __future__ import annotations

from kaizen_components import message_display as display

import re
from typing import Any

from kaizen_components.verify.code_line_audit_scan import AuditedFile
from kaizen_components.verify.code_line_audit_scan import AuditError


_PORTABLE_COMPONENT = re.compile(r"^[A-Za-z0-9._+-]+$")
_WINDOWS_RESERVED = frozenset({
    "con", "prn", "aux", "nul",
    *(f"com{number}" for number in range(1, 10)),
    *(f"lpt{number}" for number in range(1, 10)),
})


def _validate_component(name: str, *, kind: str | display.Message) -> None:
    base = name.split(".", 1)[0].casefold()
    if (
        not name
        or name in {".", ".."}
        or name.rstrip(" .") != name
        or not _PORTABLE_COMPONENT.fullmatch(name)
        or base in _WINDOWS_RESERVED
    ):
        raise display.exception(AuditError, 'core.verify.audit_errors.path.portable', kind=display.capture(kind), name=display.capture(name, conversion='r'))


def validate_new_locations(
    *,
    records: tuple[AuditedFile, ...],
    old_files: list[Any],
    matches: dict[int, AuditedFile],
    existing_directories: set[str],
) -> None:
    """Refuse a non-portable name on a new file or directory location."""

    old_by_record = {record.relative_file.casefold(): old for old, record in (
        (old, matches[old.file_id]) for old in old_files if old.file_id in matches
    )}
    for record in records:
        old = old_by_record.get(record.relative_file.casefold())
        if old is None or old.filename != record.filename:
            _validate_component(record.filename, kind=display.text('core.verify.audit_errors.kind.file'))
        # A file at the workspace root lies in the root directory, which carries no name to check.
        components = record.directory_path.split("/") if record.directory_path else []
        prefix: list[str] = []
        for component in components:
            prefix.append(component)
            if "/".join(prefix).casefold() not in existing_directories:
                _validate_component(component, kind=display.text('core.verify.audit_errors.kind.directory'))
