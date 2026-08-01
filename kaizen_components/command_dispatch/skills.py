"""Bounded args implementation functions."""

from __future__ import annotations

from ..args_support import (
    ALIAS_TO_CODE,
    KaizenDenied,
    Path,
    RENAMED_OPERATIONS,
    REPO_ROOT,
    os,
    re,
    usage_denial,
)
def canonical_operation(raw: str | None) -> str:
    if not raw:
        raise usage_denial("missing operation", required_action="run kaizen.py --help and choose an operation")
    normalized = raw.lower()
    renamed = RENAMED_OPERATIONS.get(normalized)
    if renamed:
        code, replacement = renamed
        raise KaizenDenied(
            "DENIED_OPERATION_RENAMED",
            {
                "operation": raw,
                "canonical_operation": code,
                "replacement": replacement,
                "required_action": f"rerun with {replacement}",
            },
            exit_code=2,
        )
    code = ALIAS_TO_CODE.get(normalized)
    if not code:
        raise usage_denial(
            f"unknown operation {raw!r}",
            operation=raw,
            required_action="run kaizen.py --help and use an approved operation code or alias",
        )
    return code


def _require_skill_plan_confirmation(args: argparse.Namespace) -> str:
    """Return a normalized plan hash or deny every skill mutation before its handler runs."""
    value = str(getattr(args, "confirm_plan", "") or "").strip().lower()
    if not re.fullmatch(r"[0-9a-f]{64}", value):
        raise KaizenDenied(
            "DENIED_SKILL_CONFIRM_PLAN_REQUIRED",
            {
                "required_action": (
                    "run the operation with --action plan, review the result, then rerun the mutating "
                    "action with --confirm-plan PLAN_SHA256"
                )
            },
            exit_code=2,
        )
    args.confirm_plan = value
    return value


def _skill_store_root(args: argparse.Namespace) -> Path:
    """Resolve the explicit store flag, environment override, or DEVROOT sibling convention."""
    raw = str(getattr(args, "store_root", "") or os.environ.get("KAIZEN_SKILLS_ROOT", "")).strip()
    if raw:
        candidate = Path(raw).expanduser()
        return (candidate if candidate.is_absolute() else REPO_ROOT / candidate).resolve(strict=False)
    devroot = str(os.environ.get("DEVROOT", "")).strip()
    return (Path(devroot) if devroot else REPO_ROOT.parent).joinpath("SKILLS", "skills").resolve(strict=False)


def _skill_hosts(args: argparse.Namespace) -> tuple[str, ...]:
    """Return stable host selections while keeping the no-flag default read-only and complete."""
    public_hosts = tuple(getattr(args, "host", None) or ("both",))
    expanded: list[str] = []
    for host in public_hosts:
        expanded.extend(("codex", "claude") if host == "both" else (host,))
    return tuple(dict.fromkeys(expanded))


def _skill_policy_desired(args: argparse.Namespace) -> dict[str, str]:
    """Parse repeatable policy assignments and the one-state-for-selected-skills shorthand."""
    allowed = {"on", "name-only", "user-invocable-only", "off", "default"}
    desired: dict[str, str] = {}
    for raw in getattr(args, "policy", None) or ():
        name, separator, state = str(raw).partition("=")
        name, state = name.strip(), state.strip().lower()
        if not separator or not name or state not in allowed:
            raise usage_denial(
                f"invalid skill policy assignment {raw!r}",
                required_action="pass --policy SKILL=STATE where STATE is on, name-only, user-invocable-only, off, or default",
            )
        if name in desired and desired[name] != state:
            raise usage_denial(
                f"conflicting desired policies for skill {name!r}",
                required_action="provide exactly one desired state per skill",
            )
        desired[name] = state
    shared_state = getattr(args, "desired", None)
    if shared_state:
        names = [str(name).strip() for name in (getattr(args, "skill", None) or ()) if str(name).strip()]
        if not names:
            raise usage_denial(
                "--desired requires at least one --skill",
                required_action="pair --desired STATE with one or more --skill NAME flags",
            )
        for name in names:
            if name in desired and desired[name] != shared_state:
                raise usage_denial(
                    f"conflicting desired policies for skill {name!r}",
                    required_action="use either --desired with --skill or --policy SKILL=STATE for each skill",
                )
            desired[name] = shared_state
    return desired


def _skill_management_dispatch(operation: str, args: argparse.Namespace) -> dict[str, Any]:
    """Dispatch SK1-SK5 through the stdlib-only support facade with structured denials."""
    from support_scripts.skill_management import (
        SkillManagementError,
        apply_index_plan,
        apply_link_plan,
        apply_policy_plan,
        build_index_plan,
        build_link_plan,
        build_policy_plan,
        build_policy_restore_plan,
        discover_skills,
        index_status,
        link_status,
        policy_status,
        restore_policy,
        validation_status,
    )

    project_root = REPO_ROOT
    store_root = _skill_store_root(args)
    hosts = _skill_hosts(args)
    skill_names = tuple(getattr(args, "skill", None) or ()) or None

    def ok(payload: dict[str, Any], action: str) -> dict[str, Any]:
        return {"status": "OK", "action": action, **payload}

    def codex_policy_audit() -> dict[str, Any]:
        inventory = discover_skills(project_root, store_root, ("codex",))
        return {
            "supported": False,
            "policy_mode": "audit-only",
            "complete": inventory["complete"],
            "scan_errors": inventory["scan_errors"],
            "skills": [
                {
                    "name": row["name"],
                    "valid": row["valid"],
                    "skill_md_sha256": row["skill_md_sha256"],
                    "package_sha256": row["package_sha256"],
                    "surface": row["hosts"]["codex"],
                }
                for row in inventory["skills"]
            ],
            "advisory": "Codex has no reliable project-local explicit-only skill policy; surfaced packages are audited without changing host settings.",
        }

    try:
        if operation == "SK1":
            inventory = discover_skills(project_root, store_root, hosts)
            if skill_names is not None:
                requested = set(skill_names)
                inventory["skills"] = [
                    row
                    for row in inventory["skills"]
                    if str(row.get("name")) in requested or str(row.get("source_relpath")) in requested
                ]
            inventory["count"] = len(inventory["skills"])
            return ok(inventory, "inventory")

        if operation == "SK2":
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
                    raise SkillManagementError("requested skill(s) not found in store: " + ", ".join(missing))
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
                    for key in ("scan_errors", "package_errors", "link_conflicts", "stale_indexes", "errors")
                )
            validation["store_root"] = str(store_root)
            validation["count"] = len(validation["packages"])
            return ok(validation, "validate")

        action = str(getattr(args, "action", None) or "status").strip().lower()
        args.action = action
        if operation == "SK3":
            if action == "status":
                return ok(link_status(project_root, store_root, hosts, skill_names), action)
            if action == "plan":
                return ok(build_link_plan(project_root, store_root, hosts, skill_names), action)
            if action == "apply":
                confirmation = _require_skill_plan_confirmation(args)
                return apply_link_plan(project_root, store_root, hosts, skill_names, confirm_plan=confirmation)
            raise usage_denial("SK3 action must be status, plan, or apply")

        if operation == "SK4":
            if action == "status":
                return ok(index_status(project_root, hosts), action)
            if action == "plan":
                return ok(build_index_plan(project_root, hosts), action)
            if action == "apply":
                confirmation = _require_skill_plan_confirmation(args)
                return apply_index_plan(project_root, hosts, confirm_plan=confirmation)
            raise usage_denial("SK4 action must be status, plan, or apply")

        if operation == "SK5":
            if action == "status":
                if hosts == ("codex",):
                    audit = codex_policy_audit()
                    return ok(
                        {
                            "hosts": ["codex"],
                            "supported": False,
                            "policy_mode": "audit-only",
                            "codex": audit,
                        },
                        action,
                    )
                status = policy_status(project_root)
                status["hosts"] = list(hosts)
                if "codex" in hosts:
                    status["codex"] = codex_policy_audit()
                return ok(status, action)
            if "codex" in hosts:
                raise KaizenDenied(
                    "DENIED_SKILL_POLICY_HOST_UNSUPPORTED",
                    {
                        "host": "codex",
                        "required_action": "Codex policy is audit-only; use SK5 --action status, or explicitly pass --host claude for a Claude policy plan/apply/restore",
                    },
                    exit_code=2,
                )
            if action == "plan" and getattr(args, "path", None):
                return ok(build_policy_restore_plan(project_root, args.path), "restore-plan")
            desired = _skill_policy_desired(args)
            if action in {"plan", "apply"} and not desired:
                raise usage_denial(
                    "SK5 plan/apply requires a desired policy",
                    required_action="pass --policy SKILL=STATE or pair --skill NAME with --desired STATE",
                )
            if action == "plan":
                return ok(build_policy_plan(project_root, desired), action)
            if action == "apply":
                confirmation = _require_skill_plan_confirmation(args)
                return apply_policy_plan(project_root, desired, confirm_plan=confirmation)
            if action == "restore":
                if not getattr(args, "path", None):
                    raise usage_denial(
                        "SK5 restore requires a rollback record",
                        required_action="pass --path PATH from policy status and --confirm-plan PLAN_SHA256",
                    )
                confirmation = _require_skill_plan_confirmation(args)
                return restore_policy(project_root, args.path, confirm_plan=confirmation)
            raise usage_denial("SK5 action must be status, plan, apply, or restore")
    except SkillManagementError as error:
        raise KaizenDenied(
            "DENIED_SKILL_MANAGEMENT",
            {"message": str(error), "required_action": "inspect the read-only status or plan result, correct the reported state, and retry"},
            exit_code=2,
        ) from error

    raise AssertionError(operation)


