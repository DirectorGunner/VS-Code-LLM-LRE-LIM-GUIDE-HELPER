"""Bounded skill_context implementation functions."""

from __future__ import annotations

from ..skill_context_support import (
    KaizenDenied,
    Path,
    PurePosixPath,
    REPO_ROOT,
    SkillManagementError,
    _HEX64,
    _HOSTS,
    _POLICY_STATES,
    _PUBLICATION_STATUSES,
    _SAFE_REASON,
    _SURFACE_ROOT,
    _SURFACE_STATUSES,
    _public_value,
    discover_skills,
    os,
    policy_status,
    utc_text_hash,
)
def _store_root(args: Any) -> Path:
    """Resolve an explicit store root, then KAIZEN_SKILLS_ROOT, DEVROOT, or the repo sibling."""
    raw = getattr(args, "store_root", None) or os.environ.get("KAIZEN_SKILLS_ROOT")
    if raw:
        candidate = Path(str(raw)).expanduser()
        if not candidate.is_absolute():
            candidate = REPO_ROOT / candidate
    elif os.environ.get("DEVROOT"):
        candidate = Path(os.environ["DEVROOT"]) / "SKILLS" / "skills"
    else:
        candidate = REPO_ROOT.parent / "SKILLS" / "skills"
    root = candidate.resolve(strict=False)
    if not root.is_dir():
        raise KaizenDenied(
            "DENIED_SKILL_STORE_NOT_FOUND",
            {"required_action": "pass --store-root pointing at the external SKILLS/skills directory"},
            exit_code=1,
        )
    return root


def _hosts(args: Any) -> tuple[str, ...]:
    raw = getattr(args, "host", None)
    values = list(raw) if isinstance(raw, (list, tuple)) else ([raw] if raw else list(_HOSTS))
    if "both" in values:
        values = list(_HOSTS)
    hosts: list[str] = []
    for value in values:
        host = str(value).strip().lower()
        if host not in _HOSTS:
            raise KaizenDenied(
                "DENIED_SKILL_HOST_INVALID",
                {"host": host, "allowed": [*_HOSTS, "both"], "required_action": "pass --host codex|claude|both"},
                exit_code=2,
            )
        if host not in hosts:
            hosts.append(host)
    return tuple(host for host in _HOSTS if host in hosts)


def _query_host(args: Any) -> str:
    """Require one concrete host for automatic context retrieval."""
    raw = getattr(args, "host", None)
    values = list(raw) if isinstance(raw, (list, tuple)) else ([raw] if raw else [])
    if len(values) != 1 or str(values[0]).strip().lower() not in _HOSTS:
        raise KaizenDenied(
            "DENIED_SKILL_CONTEXT_HOST_REQUIRED",
            {
                "allowed": list(_HOSTS),
                "required_action": "pass exactly one --host codex|claude so host policy cannot be bypassed",
            },
            exit_code=2,
        )
    return str(values[0]).strip().lower()


def _policy_states(hosts: tuple[str, ...]) -> dict[str, dict[str, str]]:
    """Read live project-local host policy without persisting host settings or absolute paths."""
    states: dict[str, dict[str, str]] = {host: {} for host in hosts}
    if "claude" not in hosts:
        return states
    try:
        observed = policy_status(REPO_ROOT)
    except (OSError, SkillManagementError, TypeError, ValueError) as error:
        raise KaizenDenied(
            "DENIED_SKILL_CONTEXT_POLICY_INVALID",
            {"reason": type(error).__name__, "required_action": "repair Claude project skill policy and retry"},
            exit_code=2,
        ) from error
    errors = observed.get("errors") if isinstance(observed, dict) else None
    skills = observed.get("skills") if isinstance(observed, dict) else None
    if errors or not isinstance(skills, list):
        raise KaizenDenied(
            "DENIED_SKILL_CONTEXT_POLICY_INVALID",
            {
                "error_count": len(errors) if isinstance(errors, list) else 1,
                "required_action": "repair Claude project skill policy and retry",
            },
            exit_code=2,
        )
    for item in skills:
        if not isinstance(item, dict):
            raise KaizenDenied(
                "DENIED_SKILL_CONTEXT_POLICY_INVALID",
                {"required_action": "repair malformed Claude project skill policy and retry"},
                exit_code=2,
            )
        name = str(item.get("name") or "")
        state = str(item.get("current_policy") or "")
        if not name or Path(name).name != name or state not in _POLICY_STATES or name in states["claude"]:
            raise KaizenDenied(
                "DENIED_SKILL_CONTEXT_POLICY_INVALID",
                {"required_action": "repair malformed or duplicate Claude project skill policy and retry"},
                exit_code=2,
            )
        states["claude"][name] = state
    return states


def _portable_relative(raw: Any, field: str) -> str:
    value = str(raw or "").replace("\\", "/")
    path = PurePosixPath(value)
    if not value or path.is_absolute() or ".." in path.parts or (path.parts and ":" in path.parts[0]):
        raise KaizenDenied(
            "DENIED_SKILL_CONTEXT_PATH_INVALID",
            {"field": field, "required_action": "re-run validation with a store-relative skill path"},
            exit_code=2,
        )
    return path.as_posix()


def _sha256(raw: Any, field: str) -> str:
    value = str(raw or "").lower()
    if not _HEX64.fullmatch(value):
        raise KaizenDenied(
            "DENIED_SKILL_CONTEXT_SCAN_INCOMPLETE",
            {"field": field, "required_action": "re-run package discovery and validation"},
            exit_code=2,
        )
    return value


def _portable_errors(errors: list[str], *, store_root: str, source_path: str) -> list[str]:
    """Redact known machine-absolute roots from persisted validator diagnostics."""
    replacements = ((source_path, "<skill-package>"), (store_root, "<skill-store>"))
    portable: list[str] = []
    for error in errors:
        text = error
        for raw, marker in replacements:
            for variant in {raw, raw.replace("\\", "/")} if raw else ():
                text = text.replace(variant, marker)
        portable.append(text)
    return sorted(set(portable))


def _portable_orphan_surfaces(inventory: Any, hosts: tuple[str, ...]) -> list[dict[str, str]]:
    """Validate orphan-surface diagnostics and remove machine-absolute paths."""
    raw_orphans = inventory.get("orphan_surfaces") if isinstance(inventory, dict) else None
    if not isinstance(raw_orphans, list):
        raise KaizenDenied(
            "DENIED_SKILL_CONTEXT_SCAN_INCOMPLETE",
            {"required_action": "re-run package discovery; orphan_surfaces must be a list"},
            exit_code=2,
        )
    portable: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for raw in raw_orphans:
        if not isinstance(raw, dict):
            raise KaizenDenied(
                "DENIED_SKILL_CONTEXT_SCAN_INCOMPLETE",
                {"required_action": "re-run package discovery; every orphan surface must be an object"},
                exit_code=2,
            )
        host = str(raw.get("host") or "")
        name = str(raw.get("name") or "")
        status = str(raw.get("status") or "")
        if (
            host not in hosts
            or not name
            or Path(name).name != name
            or name in {".", ".."}
            or any(ord(char) < 32 for char in name)
            or status not in {"wrong_target", "dangling_link", "real_directory"}
            or (host, name) in seen
        ):
            raise KaizenDenied(
                "DENIED_SKILL_CONTEXT_SCAN_INCOMPLETE",
                {"required_action": "repair malformed or duplicate orphan-surface diagnostics and retry"},
                exit_code=2,
            )
        seen.add((host, name))
        portable.append(
            {
                "name": name,
                "host": host,
                "status": status,
                "surface_relpath": f"{_SURFACE_ROOT[host]}/skills/{name}",
            }
        )
    return sorted(portable, key=lambda row: (_HOSTS.index(row["host"]), row["name"].casefold()))


def _portable_surface_conflicts(
    records: list[dict[str, Any]],
    orphan_surfaces: list[dict[str, str]],
) -> list[dict[str, Any]]:
    """Return unsafe host-visible surfaces without absolute paths or targets."""
    conflicts: list[dict[str, Any]] = []
    for record in records:
        for surface in record["surfaces"]:
            if surface["validation_status"] in {"wrong_target", "dangling_link", "real_directory"}:
                conflicts.append(
                    {
                        "name": record["name"],
                        "host": surface["host"],
                        "status": surface["validation_status"],
                        "surface_relpath": surface["surface_relpath"],
                        "orphan": False,
                    }
                )
    conflicts.extend({**surface, "orphan": True} for surface in orphan_surfaces)
    return sorted(
        conflicts,
        key=lambda row: (_HOSTS.index(row["host"]), str(row["name"]).casefold(), bool(row["orphan"])),
    )


def _normalize_inventory(
    inventory: Any,
    hosts: tuple[str, ...],
    policies: dict[str, dict[str, str]] | None = None,
) -> list[dict[str, Any]]:
    """Validate discovery output and reduce it to portable snapshot records."""
    if (
        not isinstance(inventory, dict)
        or inventory.get("schema_version") != 1
        or not isinstance(inventory.get("skills"), list)
        or inventory.get("complete") is not True
        or inventory.get("scan_errors")
        or inventory.get("hosts") != list(hosts)
    ):
        raise KaizenDenied(
            "DENIED_SKILL_CONTEXT_SCAN_INCOMPLETE",
            {
                "scan_errors": list(inventory.get("scan_errors") or [])[:10] if isinstance(inventory, dict) else [],
                "required_action": "repair the scan failure and re-run package discovery with the supported schema",
            },
            exit_code=2,
        )

    store_root = str(inventory.get("store_root") or "")
    policy_states = policies or {host: {} for host in hosts}
    if set(policy_states) != set(hosts) or any(not isinstance(values, dict) for values in policy_states.values()):
        raise KaizenDenied(
            "DENIED_SKILL_CONTEXT_POLICY_INVALID",
            {"required_action": "re-read host policy for the selected host scope"},
            exit_code=2,
        )
    records: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw in inventory["skills"]:
        if not isinstance(raw, dict):
            raise KaizenDenied(
                "DENIED_SKILL_CONTEXT_SCAN_INCOMPLETE",
                {"required_action": "re-run package discovery; every skill record must be an object"},
                exit_code=2,
            )
        source_relpath = _portable_relative(raw.get("source_relpath"), "source_relpath")
        source_parts = PurePosixPath(source_relpath).parts
        name = source_parts[0] if len(source_parts) == 1 else ""
        if not name or name in {".", ".."} or any(ord(char) < 32 for char in name) or name in seen:
            raise KaizenDenied(
                "DENIED_SKILL_CONTEXT_SCAN_INCOMPLETE",
                {"skill": name, "required_action": "repair duplicate or unsafe package directory names before syncing"},
                exit_code=2,
            )
        seen.add(name)
        covers_raw = raw.get("covers") or []
        if not isinstance(covers_raw, list) or any(not isinstance(item, str) for item in covers_raw):
            raise KaizenDenied(
                "DENIED_SKILL_CONTEXT_SCAN_INCOMPLETE",
                {"skill": name, "field": "covers", "required_action": "re-run package validation"},
                exit_code=2,
            )
        covers = sorted({item.strip() for item in covers_raw if item.strip()}, key=str.casefold)
        publication_status = str(raw.get("publication_status") or "")
        publication_reason = str(raw.get("publication_reason") or "")
        if publication_status not in _PUBLICATION_STATUSES or not _SAFE_REASON.fullmatch(publication_reason):
            raise KaizenDenied(
                "DENIED_SKILL_CONTEXT_SCAN_INCOMPLETE",
                {
                    "skill": name,
                    "field": "publication_status",
                    "required_action": "re-run package discovery with validated non-sensitive publication metadata",
                },
                exit_code=2,
            )
        relpath = _portable_relative(raw.get("skill_md_relative_path"), "skill_md_relative_path")
        if PurePosixPath(relpath).parts != (name, "SKILL.md"):
            raise KaizenDenied(
                "DENIED_SKILL_CONTEXT_SCAN_INCOMPLETE",
                {
                    "skill": name,
                    "field": "skill_md_relative_path",
                    "required_action": "re-run package discovery; SKILL.md must be the package-root entrypoint",
                },
                exit_code=2,
            )
        host_records = raw.get("hosts") or {}
        if not isinstance(host_records, dict):
            raise KaizenDenied(
                "DENIED_SKILL_CONTEXT_SCAN_INCOMPLETE",
                {"skill": name, "field": "hosts", "required_action": "re-run package discovery"},
                exit_code=2,
            )
        surfaces: list[dict[str, str]] = []
        for host in hosts:
            observation = host_records.get(host) or {"status": "missing"}
            if not isinstance(observation, dict):
                raise KaizenDenied(
                    "DENIED_SKILL_CONTEXT_SCAN_INCOMPLETE",
                    {"skill": name, "host": host, "required_action": "re-run package discovery"},
                    exit_code=2,
                )
            status = str(observation.get("status") or "missing")
            if status not in _SURFACE_STATUSES:
                raise KaizenDenied(
                    "DENIED_SKILL_CONTEXT_SCAN_INCOMPLETE",
                    {"skill": name, "host": host, "required_action": "re-run package discovery"},
                    exit_code=2,
                )
            path_kind = "real_directory" if status == "real_directory" else ("missing" if status == "missing" else "link")
            policy_state = str(policy_states[host].get(name, "on"))
            if policy_state not in _POLICY_STATES:
                raise KaizenDenied(
                    "DENIED_SKILL_CONTEXT_POLICY_INVALID",
                    {"skill": name, "host": host, "required_action": "repair host skill policy and retry"},
                    exit_code=2,
                )
            surfaces.append(
                {
                    "host": host,
                    "surface_relpath": f"{_SURFACE_ROOT[host]}/skills/{name}",
                    "path_kind": path_kind,
                    "validation_status": status,
                    "policy_state": policy_state,
                }
            )
        errors = raw.get("errors") or []
        if not isinstance(errors, list) or any(not isinstance(item, str) for item in errors):
            raise KaizenDenied(
                "DENIED_SKILL_CONTEXT_SCAN_INCOMPLETE",
                {"skill": name, "field": "errors", "required_action": "re-run package discovery"},
                exit_code=2,
            )
        is_valid = raw.get("valid") is True
        raw_skill_hash = str(raw.get("skill_md_sha256") or "").lower()
        skill_hash = _sha256(raw_skill_hash, "skill_md_sha256") if is_valid or raw_skill_hash else ""
        record = {
            "name": name,
            "description": str(raw.get("description") or "").strip(),
            "covers": covers,
            "skill_md_relpath": relpath,
            "skill_sha256": skill_hash,
            "package_sha256": _sha256(raw.get("package_sha256"), "package_sha256"),
            "validation_status": "valid" if is_valid else "invalid",
            "validation_errors": _portable_errors(
                errors,
                store_root=store_root,
                source_path=str(raw.get("source_path") or ""),
            ),
            "publication_status": publication_status,
            "publication_reason": publication_reason,
            "surfaces": surfaces,
        }
        for surface in surfaces:
            surface["content_hash"] = utc_text_hash(surface)
        record["content_hash"] = utc_text_hash(record)
        records.append(record)
    return sorted(records, key=lambda record: record["name"].casefold())


def _inventory_material(records: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], str]:
    """Return portable public snapshot rows and their deterministic inventory hash."""
    portable = [{key: value for key, value in record.items() if key != "content_hash"} for record in records]
    return portable, utc_text_hash({"skills": portable})


def _discover_snapshot(root: Path, hosts: tuple[str, ...]) -> tuple[list[dict[str, Any]], list[dict[str, str]], list[dict[str, Any]], str]:
    """Read and normalize one live package, surface, publication, and policy snapshot."""
    try:
        inventory = _public_value("discover_skills", discover_skills)(REPO_ROOT, root, hosts=hosts)
    except (OSError, SkillManagementError) as error:
        raise KaizenDenied(
            "DENIED_SKILL_CONTEXT_SCAN_INCOMPLETE",
            {"reason": str(error), "required_action": "repair the skill inventory scan and retry"},
            exit_code=2,
        ) from error
    orphan_surfaces = _portable_orphan_surfaces(inventory, hosts)
    records = _normalize_inventory(inventory, hosts, _policy_states(hosts))
    surface_conflicts = _portable_surface_conflicts(records, orphan_surfaces)
    _portable, inventory_hash = _inventory_material(records)
    return records, orphan_surfaces, surface_conflicts, inventory_hash


