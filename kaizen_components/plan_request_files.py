"""Resolve and check a plan request file before any plan write.

A request file sits directly in an allocated work folder: PLAN_INITIALIZE.json and TASKLIST.json for creation,
and the timestamped revision files for revisions. The checks run in order, each refusing with the exact next
command: the path lies in an allocated folder of the work root with no link or junction on the way down, the
file name is the fixed name or matches the fixed pattern, the folder is a recorded allocation, and the
allocation is unbound for a creation or is the revised plan's own folder for a revision.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from kaizen_components.denials import KaizenDenied
from kaizen_components.language_text import command, flag, word
from kaizen_components.paths import DATA_ROOT, WORK_ROOT, relative_posix, shown_error
from kaizen_components.workspace_allocation import WorkContainmentError, require_work_descendant


@dataclass(frozen=True)
class ResolvedRequest:
    """One checked request file: its absolute path, its folder, the folder's stored work_path, and the
    allocation row that records the folder."""

    path: Path
    folder: Path
    work_path: str
    allocation_id: str


def initialize_command(plan_type: str = "plan") -> str:
    return f"kaizen.py {command('scope', plan_type, 'create')} {flag('--initialize')} <three_or_four_words>"


def unbound_allocations(conn: Any) -> list[dict[str, str]]:
    """Every allocation no plans row holds, oldest first."""

    rows = conn.execute(
        "SELECT work_path, created_at FROM work_allocation WHERE NOT EXISTS "
        "(SELECT 1 FROM plans WHERE plans.work_path = work_allocation.work_path) "
        "ORDER BY created_at, work_path"
    ).fetchall()
    return [{"work_path": row[0], "created_at": row[1]} for row in rows]


def _name_matches(name: str, expected_name: str | re.Pattern) -> bool:
    if isinstance(expected_name, re.Pattern):
        return expected_name.fullmatch(name) is not None
    return name == expected_name


def resolve_request_file(conn: Any, raw_path: str, expected_name: str | re.Pattern, *, bound_to: str | None,
                         plan_type: str = "plan") -> ResolvedRequest:
    """Check one request file path; bound_to None asks for an unbound allocation, a plan id for that plan's folder."""

    raw = Path(raw_path)
    candidate = raw if raw.is_absolute() else DATA_ROOT / raw
    try:
        resolved = require_work_descendant(candidate, anchor=WORK_ROOT)
    except WorkContainmentError as error:
        raise KaizenDenied(
            "DENIED_REQUEST_PATH_OUTSIDE_WORK",
            {"path": raw_path, "message": shown_error(error),
             "required_action": word('runtime.scope.request.outside_work',
                                     command_initialize=initialize_command(plan_type))},
            exit_code=2,
        ) from error
    required = expected_name.pattern if isinstance(expected_name, re.Pattern) else expected_name
    if not _name_matches(resolved.name, expected_name):
        raise KaizenDenied(
            "DENIED_REQUEST_FILE_NAME",
            {"path": raw_path, "required_name": required,
             "required_action": word('runtime.scope.request.file_name', required=required)},
            exit_code=2,
        )
    folder = resolved.parent
    work_path = relative_posix(DATA_ROOT, folder)
    allocation = conn.execute("SELECT id FROM work_allocation WHERE work_path=?", (work_path,)).fetchone()
    if allocation is None:
        raise KaizenDenied(
            "DENIED_ALLOCATION_UNKNOWN",
            {"work_path": work_path, "unbound_allocations": unbound_allocations(conn),
             "required_action": word('runtime.scope.request.allocation_unknown',
                                     command_initialize=initialize_command(plan_type))},
            exit_code=2,
        )
    if bound_to is None:
        bound = conn.execute(
            "SELECT id, plan_type FROM plans WHERE work_path=? ORDER BY id LIMIT 1", (work_path,)
        ).fetchone()
        if bound is not None:
            raise KaizenDenied(
                "DENIED_ALLOCATION_BOUND",
                {"work_path": work_path, "plan_id": bound[0],
                 "required_action": word('runtime.scope.request.allocation_bound', plan_id=bound[0],
                                         command_revise=f"kaizen.py {command('scope', bound[1], 'revise')} "
                                                        f"{flag('--id')} {bound[0]}")},
                exit_code=2,
            )
    else:
        stored = conn.execute("SELECT work_path FROM plans WHERE id=?", (bound_to,)).fetchone()
        plan_folder = stored[0] if stored is not None else None
        if plan_folder != work_path:
            raise KaizenDenied(
                "DENIED_REQUEST_FOLDER_MISMATCH",
                {"work_path": work_path, "plan_id": bound_to, "plan_work_path": plan_folder,
                 "required_action": word('runtime.scope.request.folder_mismatch', plan_work_path=plan_folder)},
                exit_code=2,
            )
    return ResolvedRequest(path=resolved, folder=folder, work_path=work_path, allocation_id=allocation[0])


def sibling_file(resolved: ResolvedRequest, name: str) -> Path:
    """The absolute path of another fixed-name file in the same folder."""

    return resolved.folder / name


def record_consumed(conn: Any, plan_id: str, resolved: ResolvedRequest | Path, revision_id: str) -> None:
    """Record one request file the plan consumed, a checked request or the path of a fixed-name file beside one, with
    its sha256, so its name is never used again for that plan."""

    from kaizen_components.db import now
    from kaizen_components.hashing import file_sha256

    path = resolved.path if isinstance(resolved, ResolvedRequest) else resolved
    conn.execute(
        "INSERT INTO plan_request_file (plan_id,file_name,file_sha256,consumed_at,revision_id) VALUES (?,?,?,?,?)",
        (plan_id, path.name, file_sha256(path), now(), revision_id),
    )


def used_name(conn: Any, plan_id: str, name: str) -> bool:
    """Whether the plan already consumed a request file of this name."""

    return conn.execute(
        "SELECT 1 FROM plan_request_file WHERE plan_id=? AND file_name=?", (plan_id, name)
    ).fetchone() is not None


__all__ = ["ResolvedRequest", "initialize_command", "record_consumed", "resolve_request_file", "sibling_file",
           "unbound_allocations", "used_name"]
