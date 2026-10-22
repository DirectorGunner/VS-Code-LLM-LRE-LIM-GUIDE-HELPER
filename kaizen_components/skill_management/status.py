"""Aggregate read-only validation status for skill validation and operator diagnostics."""

from __future__ import annotations

import os
from typing import Any

from kaizen_components.language_text import word
from .core import SCHEMA_VERSION
from .discovery import discover_skills


def validation_status(
    project_root: str | os.PathLike[str],
    store_root: str | os.PathLike[str],
    hosts: tuple[str, ...] | list[str] = ("codex", "claude"),
) -> dict[str, Any]:
    """Report each store skill's package hashes and folder-link state on each host.

    A skill fails on a host entry that is a dangling link, a link to another target, or a real directory in
    place of the link, or on a package with no readable SKILL.md. A host entry that names no store skill is
    reported as an orphan link conflict."""
    inventory = discover_skills(project_root, store_root, hosts)
    package_errors = [
        {"name": row["name"], "errors": row["errors"]}
        for row in inventory["skills"]
        if not row["valid"]
    ]
    link_conflicts: list[dict[str, object]] = []
    for row in inventory["skills"]:
        for host, surface in row["hosts"].items():
            if surface["status"] in {"wrong_target", "dangling_link", "real_directory"}:
                link_conflicts.append(
                    {
                        "name": row["name"],
                        "host": host,
                        "status": surface["status"],
                        "path": surface["path"],
                    }
                )
    for orphan in inventory["orphan_surfaces"]:
        link_conflicts.append(
            {
                "name": orphan.get("name"),
                "host": orphan.get("host"),
                "status": orphan.get("status"),
                "path": orphan.get("path"),
                "orphan": True,
                "reason": word('runtime.skill_management.answer.surface_entry_absent_authoritative'),
            }
        )
    errors = list(inventory["scan_errors"])
    valid = bool(inventory["complete"]) and not package_errors and not link_conflicts and not errors
    return {
        "schema_version": SCHEMA_VERSION,
        "valid": valid,
        "complete": inventory["complete"],
        "scan_errors": inventory["scan_errors"],
        "packages": inventory["skills"],
        "orphan_surfaces": inventory["orphan_surfaces"],
        "package_errors": package_errors,
        "link_conflicts": link_conflicts,
        "errors": sorted(set(str(error) for error in errors)),
    }
