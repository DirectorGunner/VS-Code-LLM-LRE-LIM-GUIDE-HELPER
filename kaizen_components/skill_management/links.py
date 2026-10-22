"""Project skill-link status, surface parity, deterministic planning, and confirmed apply."""

from __future__ import annotations

from kaizen_components.language_text import word
from kaizen_components.message_display import Message, capture, exception, text

import os
import subprocess
from pathlib import Path
from typing import Any

from kaizen_components.paths import shown_error
from .core import (
    rollback_suffix,
    SCHEMA_VERSION,
    SkillManagementError,
    assert_under,
    finalize_plan,
    is_directory_link,
    link_target,
    path_text,
    require_confirmation,
    require_hosts,
    require_plan_clean,
    resolved,
    same_path,
    surface_root,
)
from .discovery import classify_surface, discover_skills


def link_status(
    project_root: str | os.PathLike[str],
    store_root: str | os.PathLike[str],
    hosts: tuple[str, ...] | list[str] = ("codex", "claude"),
    skill_names: tuple[str, ...] | list[str] | None = None,
) -> dict[str, Any]:
    """Return read-only link state for store skills and project surfaces."""
    inventory = discover_skills(project_root, store_root, hosts)
    requested = set(str(name) for name in skill_names) if skill_names is not None else None
    if requested is not None:
        inventory["skills"] = [
            row for row in inventory["skills"] if str(row["name"]) in requested
        ]
    counts: dict[str, int] = {}
    for skill in inventory["skills"]:
        for surface in skill["hosts"].values():
            status = str(surface["status"])
            counts[status] = counts.get(status, 0) + 1
    inventory["counts"] = dict(sorted(counts.items()))
    return inventory


def link_parity(
    project_root: str | os.PathLike[str],
    hosts: tuple[str, ...] | list[str] = ("codex", "claude"),
) -> dict[str, Any]:
    """Read the folder links under each host surface and report every link one surface holds and another lacks.

    Nothing here writes a link. An absent surface holds no links, so every link its peers hold is reported
    as lacking there, and the required_action names the link plan that creates them.
    """
    project = resolved(project_root)
    selected = require_hosts(hosts)
    links: dict[str, list[str]] = {}
    errors: list[str] = []
    for host in selected:
        root = surface_root(project, host)
        names: list[str] = []
        if root.is_dir():
            try:
                names = sorted((child.name for child in root.iterdir() if is_directory_link(child)), key=str.casefold)
            except OSError as exc:
                errors.append(f"cannot enumerate {host} skill surface {path_text(root)}: {type(exc).__name__}: {shown_error(exc)}")
        links[host] = names
    union = set().union(*links.values())
    findings = [
        {
            "code": "skill-link-parity",
            "host": host,
            "path": path_text(surface_root(project, host)),
            "missing": sorted(union - set(links[host]), key=str.casefold),
            "required_action": (
                word('runtime.skill_management.required_action.run_manage_skills_register', host=host)
            ),
        }
        for host in selected
        if union - set(links[host])
    ]
    return {
        "hosts": list(selected),
        "links": links,
        "parity": not findings and not errors,
        "findings": findings,
        "errors": errors,
    }


def build_link_plan(
    project_root: str | os.PathLike[str],
    store_root: str | os.PathLike[str],
    hosts: tuple[str, ...] | list[str] = ("codex", "claude"),
    skill_names: tuple[str, ...] | list[str] | None = None,
    prune: bool = False,
) -> dict[str, Any]:
    """Build a read-only plan for project skill links.

    Missing links become ``create_link`` operations. Existing real directories,
    dangling links, and links to a different target are reported as hard errors;
    they are never replaced. Removal is planned only when ``prune=True``.
    """
    project = resolved(project_root)
    store = resolved(store_root)
    selected_hosts = require_hosts(hosts)
    requested = None if skill_names is None else tuple(sorted(set(str(name) for name in skill_names if str(name))))
    inventory = discover_skills(project, store, selected_hosts)
    by_rel = {str(row["name"]): row for row in inventory["skills"]}
    errors: list[str] = []
    operations: list[dict[str, Any]] = []
    if not inventory["complete"]:
        errors.extend(inventory["scan_errors"])
    if requested is None or not requested:
        errors.append("link planning requires at least one explicit skill_names entry")
    desired_names = [] if requested is None else list(requested)
    unknown = sorted(set(desired_names) - set(by_rel))
    if unknown:
        errors.append("requested skill(s) not found in store: " + ", ".join(unknown))
    for name in desired_names:
        row = by_rel.get(name)
        if row is None:
            continue
        if not row["valid"]:
            errors.append(f"skill `{name}` failed package validation: " + "; ".join(row["errors"]))
            continue
        for host in selected_hosts:
            surface = row["hosts"][host]
            status = surface["status"]
            if status == "missing":
                operations.append(
                    {
                        "op": "create_link",
                        "host": host,
                        "name": name,
                        "path": surface["path"],
                        "target": row["source_path"],
                    }
                )
            elif status != "correct":
                errors.append(
                    f"{host}/{name} is {status}; refusing to replace it ({surface['path']})"
                )
    if prune:
        desired = set(desired_names)
        for host in selected_hosts:
            root = surface_root(project, host)
            if not root.is_dir():
                continue
            try:
                children = sorted(root.iterdir(), key=lambda item: item.name.casefold())
            except OSError as exc:
                errors.append(f"cannot inspect {path_text(root)}: {type(exc).__name__}: {shown_error(exc)}")
                continue
            for child in children:
                if child.name.startswith(".") or child.name in desired:
                    continue
                if not os.path.lexists(child):
                    continue
                if not is_directory_link(child):
                    errors.append(f"{host}/{child.name} is a real directory; refusing to prune it")
                    continue
                target = link_target(child)
                if target is None or not target.exists():
                    errors.append(f"{host}/{child.name} is a dangling link; refusing to prune it")
                    continue
                operations.append(
                    {
                        "op": "remove_link",
                        "host": host,
                        "name": child.name,
                        "path": path_text(child),
                        "target": path_text(target),
                    }
                )
    operations.sort(key=lambda row: (str(row["host"]), str(row["name"]), str(row["op"])))
    return finalize_plan(
        {
            "schema_version": SCHEMA_VERSION,
            "kind": "skill-links",
            "project_root": path_text(project),
            "store_root": path_text(store),
            "hosts": list(selected_hosts),
            "skill_names": list(requested) if requested is not None else None,
            "prune": bool(prune),
            "operations": operations,
            "errors": sorted(set(errors)),
        }
    )


def _create_directory_link(path: Path, target: Path) -> None:
    """Create one directory symlink (POSIX) or junction (Windows)."""
    if os.path.lexists(path):
        raise exception(SkillManagementError, 'core.manage.skills.links.appeared', path=capture(path))
    if not target.is_dir():
        raise exception(SkillManagementError, 'core.manage.skills.links.target', target=capture(target))
    path.parent.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        unsafe = "&|<>^%!\r\n"
        if any(character in str(path) or character in str(target) for character in unsafe):
            raise exception(SkillManagementError, 'core.manage.skills.links.metacharacters')
        proc = subprocess.run(
            ["cmd.exe", "/d", "/c", "mklink", "/J", str(path), str(target)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout).strip()
            raise exception(SkillManagementError, 'core.manage.skills.links.create', path=capture(path), detail=capture(detail or proc.returncode))
    else:
        os.symlink(target, path, target_is_directory=True)


def _verify_directory_link(path: Path, target: Path) -> None:
    """Verify that one created directory link resolves to its planned target."""
    actual = link_target(path)
    if actual is None or not same_path(actual, target):
        raise exception(SkillManagementError, 'core.manage.skills.links.verify', path=capture(path))


def _remove_directory_link(path: Path, expected_target: Path) -> None:
    """Remove one verified link/junction without touching its target."""
    actual = link_target(path)
    if actual is None or not same_path(actual, expected_target):
        raise exception(SkillManagementError, 'core.manage.skills.links.remove', path=capture(path))
    if path.is_symlink():
        path.unlink()
    else:
        os.rmdir(path)


def apply_link_plan(
    project_root: str | os.PathLike[str],
    store_root: str | os.PathLike[str],
    hosts: tuple[str, ...] | list[str] = ("codex", "claude"),
    skill_names: tuple[str, ...] | list[str] | None = None,
    prune: bool = False,
    confirm_plan: str | None = None,
) -> dict[str, Any]:
    """Recompute, confirm, and apply a skill-link plan with rollback on error."""
    plan = build_link_plan(project_root, store_root, hosts, skill_names, prune)
    require_confirmation(plan, confirm_plan)
    require_plan_clean(plan)
    project = resolved(project_root)
    created: list[tuple[Path, Path]] = []
    removed: list[tuple[Path, Path]] = []
    try:
        for operation in plan["operations"]:
            if operation["op"] != "create_link":
                continue
            path = assert_under(project, resolved(operation["path"]))
            target = resolved(operation["target"])
            _create_directory_link(path, target)
            created.append((path, target))
            _verify_directory_link(path, target)
        for operation in plan["operations"]:
            if operation["op"] != "remove_link":
                continue
            path = Path(os.path.abspath(str(operation["path"])))
            assert_under(project, path.parent)
            target = resolved(operation["target"])
            _remove_directory_link(path, target)
            removed.append((path, target))
    except Exception as exc:
        rollback_errors: list[Message] = []
        for path, target in reversed(removed):
            try:
                _create_directory_link(path, target)
                _verify_directory_link(path, target)
            except Exception as rollback_exc:
                rollback_errors.append(text('core.manage.skills.links.rollback_restore', path=capture(path), error=capture(rollback_exc)))
        for path, target in reversed(created):
            try:
                if os.path.lexists(path):
                    _remove_directory_link(path, target)
            except Exception as rollback_exc:
                rollback_errors.append(text('core.manage.skills.links.rollback_remove', path=capture(path), error=capture(rollback_exc)))
        suffix = rollback_suffix(rollback_errors)
        raise exception(SkillManagementError, 'core.manage.skills.links.apply', error=capture(exc), suffix=capture(suffix)) from exc
    return {
        "schema_version": SCHEMA_VERSION,
        "status": "OK",
        "action": "apply",
        "kind": "skill-links",
        "plan_sha256": plan["plan_sha256"],
        "applied": len(plan["operations"]),
        "restart_required": bool(plan["operations"]),
        "operations": plan["operations"],
    }
