"""The harness status that `manage harness status` serves: doctrine drift, broken language texts, and what is waiting.

One read-only call. Every section is a count; a section flag expands it to the waiting records as
id to title. Nothing here writes a row; the language check may refresh its cache under runtime/.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from kaizen_components.db import fetch_all, fetch_one
from kaizen_components.denials import KaizenDenied
from kaizen_components.hashing import file_sha256
from kaizen_components.paths import ENGINE_ROOT

# Section name, its harness status key, and the query that lists its waiting records as (id, title).
SECTIONS: tuple[tuple[str, str, str], ...] = (
    ("goals", "goals_ready",
     "SELECT id, title FROM goals WHERE state = 'ready' ORDER BY created_at, id"),
    ("programs", "programs_ready",
     "SELECT id, title FROM programs WHERE state = 'ready' ORDER BY created_at, id"),
    ("programs_progressing", "programs_progressing",
     "SELECT id, title FROM programs WHERE state = 'progressing' ORDER BY created_at, id"),
    ("plans", "plans_ready",
     "SELECT id, title FROM plans WHERE state = 'ready' ORDER BY created_at, id"),
    ("plans_progressing", "plans_progressing",
     "SELECT id, title FROM plans WHERE state = 'progressing' ORDER BY created_at, id"),
    ("learning", "learning_issues",
     "SELECT id, title FROM learning WHERE status = 'active' ORDER BY created_at, id"),
    ("learned", "learned_issues",
     "SELECT id, title FROM learned WHERE status = 'active' ORDER BY created_at, id"),
    ("gotcha", "gotcha_issues",
     "SELECT id, title FROM gotcha WHERE status = 'active' ORDER BY created_at, id"),
    ("blockers", "open_blockers",
     "SELECT id, title FROM blocker WHERE state = 'open' ORDER BY created_at, id"),
    ("allocations", "work_allocations_unbound",
     "SELECT id, work_path FROM work_allocation WHERE work_path NOT IN "
     "(SELECT work_path FROM plans WHERE work_path IS NOT NULL) ORDER BY created_at, id"),
)
SECTION_NAMES: tuple[str, ...] = tuple(name for name, _key, _sql in SECTIONS)


def _doctrine_source_path(source_doc: str) -> Path | None:
    """Resolve one stored doctrine source beneath the engine root, or refuse it."""
    try:
        candidate = (ENGINE_ROOT / source_doc).resolve()
        candidate.relative_to(ENGINE_ROOT)
    except (OSError, RuntimeError, ValueError):
        return None
    return candidate


def _drifted_docs(stored_hashes: dict[str, str]) -> list[str]:
    """The defining documents whose current hash differs from the served sync's stored hash."""
    # The full discovered source set, so definition-document drift reports here too. Imported
    # at call time: resolving the name runs authority-document discovery over the tool root.
    from kaizen_components.doctrine.itemizer import DOCTRINE_SOURCE_DOCS
    from kaizen_components.doctrine.bootstrap_template import LOCAL_INSTRUCTION_FILES

    drifted: list[str] = []
    for source_doc in sorted((set(DOCTRINE_SOURCE_DOCS) | set(stored_hashes)) - LOCAL_INSTRUCTION_FILES):
        if source_doc not in stored_hashes:
            drifted.append(source_doc)
            continue
        path = _doctrine_source_path(source_doc)
        if path is None or not path.is_file():
            drifted.append(source_doc)
            continue
        try:
            current_hash = file_sha256(path)
        except OSError:
            drifted.append(source_doc)
            continue
        if current_hash != stored_hashes[source_doc]:
            drifted.append(source_doc)
    return drifted


def doctrine_drift() -> list[str] | str:
    """The drifted defining documents, or "unsynced" when doctrine has never been synced."""
    sync_row = fetch_one(
        "SELECT doc_hashes FROM doctrine_sync ORDER BY created_at DESC, id DESC LIMIT 1"
    )
    if sync_row is None:
        return "unsynced"
    stored_hashes = json.loads(sync_row[0])
    if not isinstance(stored_hashes, dict):
        raise ValueError("doctrine_sync.doc_hashes must decode to an object")
    return _drifted_docs(stored_hashes)


def projects_missing() -> int | None:
    """The registered projects whose Kaizen folder exists and whose code folder is found neither at $DEVROOT/<project>
    nor by identity among the direct children of $DEVROOT; None when pointers exist and DEVROOT does not resolve."""

    import os

    from kaizen_components.project_selection import (
        PROJECTS, identity, live_pointers, read_database_pointers, resolve_variable, same_name,
    )

    pointers = read_database_pointers()
    if not pointers:
        return 0
    try:
        devroot = resolve_variable("DEVROOT")
    except KaizenDenied:
        return None
    unnamed = [row for row in live_pointers(devroot / PROJECTS, pointers) if not (devroot / row["project"]).is_dir()]
    if not unnamed:
        return 0
    found = {identity(Path(entry.path)) for entry in os.scandir(devroot)
             if entry.is_dir() and not same_name(entry.name, PROJECTS)}
    return sum(1 for row in unnamed if row["identity"] not in found)


def harness_status(expand: tuple[str, ...] = ()) -> dict[str, Any]:
    """The harness status: doctrine drift, the broken language pack files and undeclared keys, one count per
    section, and the help pointer.

    Each name in ``expand`` replaces that section's count with its waiting records as id to title.
    A count of zero is reported, because nothing waiting is a fact a resuming session acts on. Run in
    $KAIZEN, it also counts the registered projects whose code folder is gone; a project's answer
    carries no such key, since it answers for that project alone (ruling 5).
    """
    from kaizen_components.doctrine.bootstrap_maintenance import readiness

    result: dict[str, Any] = {"status": "OK", **readiness()}
    if "doctrine_drift" not in result:
        result["doctrine_drift"] = doctrine_drift()
    from kaizen_components.savmi.catalogue import language_problems

    # The pack files whose texts fall back, and the keys a problem names that no pack file declares.
    result["language_files_broken"], result["language_keys_undeclared"] = language_problems()
    for name, key, sql in SECTIONS:
        try:
            rows = fetch_all(sql)
        except KaizenDenied as denied:
            # A database behind the declared schema cannot count this section; it serves null.
            if denied.code != "DENIED_SCHEMA_STATUS":
                raise
            result[key] = None
            continue
        result[key] = {row[0]: row[1] for row in rows} if name in expand else len(rows)
    from kaizen_components.project_selection import SELECTION

    if SELECTION.kind == "kaizen":
        result["projects_missing"] = projects_missing()
    result["help"] = "use --help for more info"
    return result
