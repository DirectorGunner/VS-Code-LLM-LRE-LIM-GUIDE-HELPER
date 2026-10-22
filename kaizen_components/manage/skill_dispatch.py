"""Skill-management dispatch for the `manage skills` verbs, and the plan confirmation every skill mutation needs."""

from __future__ import annotations

from kaizen_components.denial_display import attach_denial
from kaizen_components.message_display import capture

from kaizen_components.language_text import word, command, flag as language_flag

import os
import re
from pathlib import Path
from typing import Any, TYPE_CHECKING

from kaizen_components.denials import KaizenDenied, usage_denial
from kaizen_components.paths import DATA_ROOT, TOOL_ROOT, named_join

if TYPE_CHECKING:
    import argparse
    from types import SimpleNamespace


def _require_skill_plan_confirmation(args: argparse.Namespace | SimpleNamespace) -> str:
    """Return a normalized plan hash or deny every skill mutation before its handler runs."""
    value = str(getattr(args, "confirm_plan", "") or "").strip().lower()
    if not re.fullmatch(r"[0-9a-f]{64}", value):
        raise KaizenDenied(
            "DENIED_SKILL_CONFIRM_PLAN_REQUIRED",
            {
                "required_action": (
                    word('runtime.manage.adapters.skills.confirm_plan',
                         command_manage_skills_reconcile=command('manage', 'skills', 'reconcile'),
                         flag_input_json=language_flag('--input_json'), field_confirm_plan=word('field.confirm_plan'),
                         field_action=word('field.action'), value_plan=word('choice.plan_action.plan'))
                )
            },
            exit_code=2,
        )
    args.confirm_plan = value
    return value


def _declared_root(variable: str) -> Path | None:
    raw = str(os.environ.get(variable, "")).strip()
    return Path(raw).expanduser().resolve(strict=False) if raw else None


def _skill_store_root(args: argparse.Namespace | SimpleNamespace) -> Path:
    """Resolve the explicit store flag, then KAIZEN_SKILLS_ROOT, then DEVSKILLS, else the DEVROOT sibling convention.

    A named store, a relative one taken from the tool root, must lie inside $DEVSKILLS, $DEVROOT or $KAIZEN, so the
    value alone opens no other folder. With no store named and DEVROOT undeclared there is no store to resolve.
    """
    named = [(name, str(value).strip()) for name, value in (
        ("store_root", getattr(args, "store_root", "") or ""),
        ("KAIZEN_SKILLS_ROOT", os.environ.get("KAIZEN_SKILLS_ROOT", "")),
        ("DEVSKILLS", os.environ.get("DEVSKILLS", ""))) if str(value).strip()]
    devroot = _declared_root("DEVROOT")
    if not named:
        if devroot is None:
            raise KaizenDenied("DENIED_DEVROOT_UNDECLARED", {
                "required_action": word('runtime.manage.adapters.skills.store_setting', flag_input_json=language_flag('--input_json'), field_store_root=word('field.store_root')),
            }, exit_code=2)
        return devroot.joinpath("SKILLS").resolve(strict=False)
    field, raw = named[0]
    store = named_join(os.path.expanduser(raw))[1].resolve(strict=False)
    roots = [root for root in (_declared_root("DEVSKILLS"), devroot, TOOL_ROOT) if root is not None]
    if not any(store == root or root in store.parents for root in roots):
        raise KaizenDenied("DENIED_SKILL_STORE_OUTSIDE_ROOTS", {
            "field": field, "roots": ["DEVSKILLS", "DEVROOT", "KAIZEN"],
            "required_action": word('runtime.manage.adapters.skills.store_roots'),
        }, exit_code=2)
    return store


def _skill_hosts(args: argparse.Namespace | SimpleNamespace) -> tuple[str, ...]:
    """Return stable host selections while keeping the no-flag default read-only and complete."""
    public_hosts = tuple(getattr(args, "host", None) or ("both",))
    expanded: list[str] = []
    for host in public_hosts:
        expanded.extend(("codex", "claude") if host == "both" else (host,))
    return tuple(dict.fromkeys(expanded))


def _skill_management_dispatch(verb: str, args: argparse.Namespace | SimpleNamespace) -> dict[str, Any]:
    """Dispatch skill search, register and rebuild through the stdlib-only facade, with structured denials."""
    from kaizen_components.skill_management import (
        SkillManagementError,
        apply_link_plan,
        apply_store_index_plan,
        build_link_plan,
        build_store_index_plan,
        index_status,
        link_status,
        validation_status,
    )

    project_root = DATA_ROOT
    store_root = _skill_store_root(args)
    hosts = _skill_hosts(args)
    skill_names = tuple(getattr(args, "skill", None) or ()) or None

    def ok(payload: dict[str, Any], action: str) -> dict[str, Any]:
        return {"status": "OK", "action": action, **payload}

    try:
        if verb == "search":
            validation = validation_status(project_root, store_root, hosts)
            if skill_names is not None:
                requested = set(skill_names)
                packages = [
                    row
                    for row in validation["packages"]
                    if str(row.get("name")) in requested or str(row.get("source_relpath")) in requested
                ]
                matched = {
                    value
                    for row in packages
                    for value in (str(row.get("name")), str(row.get("source_relpath")))
                    if value in requested
                }
                missing = sorted(requested - matched)
                if missing:
                    raise SkillManagementError(word('runtime.manage.adapters.skills.names_missing', names=f"{', '.join(missing)}"))
                names = {str(row.get("name")) for row in packages}
                validation["packages"] = packages
                validation["package_errors"] = [
                    row for row in validation["package_errors"] if str(row.get("name")) in names
                ]
                validation["link_conflicts"] = [
                    row for row in validation["link_conflicts"] if str(row.get("name")) in names
                ]
                validation["valid"] = bool(validation["complete"]) and not any(
                    validation[key]
                    for key in ("scan_errors", "package_errors", "link_conflicts", "errors")
                )
            validation["store_root"] = str(store_root)
            validation["count"] = len(validation["packages"])
            return ok(validation, "validate")

        action = str(getattr(args, "action", None) or "status").strip().lower()
        args.action = action
        if verb == "register":
            if action == "status":
                return ok(link_status(project_root, store_root, hosts, skill_names), action)
            if action == "plan":
                return ok(build_link_plan(project_root, store_root, hosts, skill_names), action)
            if action == "apply":
                confirmation = _require_skill_plan_confirmation(args)
                return apply_link_plan(project_root, store_root, hosts, skill_names, confirm_plan=confirmation)
            raise usage_denial(
                word('runtime.manage.adapters.skills.register_action', verb_register=word('verb.register'),
                     value_status=word('choice.skill_action.status'), value_plan=word('choice.skill_action.plan'),
                     value_apply=word('choice.skill_action.apply')),
                required_action=word('runtime.manage.adapters.skills.usage_action', flag_help=language_flag('--help')),
            )

        if verb == "rebuild":
            if action == "status":
                return ok(index_status(store_root), action)
            if action == "plan":
                return ok(build_store_index_plan(store_root), action)
            if action == "apply":
                confirmation = _require_skill_plan_confirmation(args)
                return apply_store_index_plan(store_root, confirm_plan=confirmation)
            raise usage_denial(
                word('runtime.manage.adapters.skills.rebuild_action', verb_rebuild=word('verb.rebuild'),
                     value_status=word('choice.skill_action.status'), value_plan=word('choice.skill_action.plan'),
                     value_apply=word('choice.skill_action.apply')),
                required_action=word('runtime.manage.adapters.skills.usage_action', flag_help=language_flag('--help')),
            )
    except SkillManagementError as error:
        owned_error = capture(error, conversion="s")
        raise attach_denial(KaizenDenied(
            "DENIED_SKILL_MANAGEMENT",
            {"message": owned_error.canonical, "required_action": word('runtime.manage.adapters.skills.recovery')},
            exit_code=2,
        ), message=owned_error) from error

    raise AssertionError(verb)


