"""Bounded top-level function fragments for kaizen_components.session_records."""

from __future__ import annotations

from ..session_records_support import (
    DB_ROOT,
    KaizenDenied,
    PERMISSION_MODES,
    REPO_ROOT,
    _DEFAULT_PLAN_ROOTS,
    assert_redacted,
    fetch_all,
    fetch_one,
    json,
    new_id,
    now,
    path_in_repo,
    utc_text_hash,
    validate_record,
    write_tx,
)
from .session_lifecycle import (
    _payload,
    _text,
)
from ..legacy_test_rows import product_row_flag, reject_legacy_test_write
def _validate_designated_roots(roots: Any) -> list[str]:
    """Validate + normalize a designated_write_roots list (the C6 root rules, applied at set time).

    Each root must be a repo-relative string that resolves (dereferencing junctions/symlinks via
    .resolve()) to an EXISTING directory strictly under REPO_ROOT and not under AI/db. Returns the
    normalized (repo-relative, forward-slash) list; raises KaizenDenied on the first violation. An empty
    list is valid (read-only Plan)."""
    if not isinstance(roots, list):
        raise KaizenDenied(
            "DENIED_MODE_PROFILE_ROOTS",
            {"required_action": "designated_write_roots must be a JSON list of repo-relative paths"},
            exit_code=2,
        )
    db_resolved = DB_ROOT.resolve()
    repo_resolved = REPO_ROOT.resolve()
    normalized: list[str] = []
    for raw in roots:
        if not isinstance(raw, str) or not raw.strip():
            raise KaizenDenied(
                "DENIED_MODE_PROFILE_ROOTS",
                {"root": raw, "required_action": "each designated root must be a non-empty repo-relative path"},
                exit_code=2,
            )
        candidate = (REPO_ROOT / raw).resolve()
        # path_in_repo (assert_under with .resolve()) rejects ../ traversal AND a junction/symlink whose
        # target leaves the repo -- the resolved path must stay under REPO_ROOT.
        if not path_in_repo(candidate) or candidate == repo_resolved:
            raise KaizenDenied(
                "DENIED_MODE_PROFILE_ROOT_ESCAPE",
                {"root": raw, "resolved": str(candidate),
                 "required_action": "a designated root must resolve to a directory strictly inside the repo (no traversal/junction escape)"},
                exit_code=2,
            )
        if candidate == db_resolved or db_resolved in candidate.parents:
            raise KaizenDenied(
                "DENIED_MODE_PROFILE_ROOT_PROTECTED",
                {"root": raw, "required_action": "AI/db can never be a designated write root"},
                exit_code=2,
            )
        if not candidate.is_dir():
            raise KaizenDenied(
                "DENIED_MODE_PROFILE_ROOT_MISSING",
                {"root": raw, "resolved": str(candidate),
                 "required_action": "a designated root must already exist under the repo root"},
                exit_code=2,
            )
        rel = candidate.relative_to(repo_resolved).as_posix()
        if rel not in normalized:
            normalized.append(rel)
    return normalized
def _seed_default_plan(is_test: bool = False) -> dict[str, Any]:
    """Seed the default Plan profile (permission_mode=plan, designated_write_roots=AI/work+AI/generation
    that exist) when no 'plan' row exists yet. Idempotent: a no-op once the row is present. Returns the
    stored profile dict."""
    existing = _fetch_mode_profile_row("plan")
    if existing is not None:
        return _profile_row_to_dict(existing)
    seed_roots = [r for r in _DEFAULT_PLAN_ROOTS if (REPO_ROOT / r).is_dir()]
    profile = {"permission_mode": "plan", "designated_write_roots": seed_roots}
    return _upsert_mode_profile("plan", profile, is_test=is_test, summary="Default read/plan write roots.")
def _fetch_mode_profile_row(name: str) -> tuple[Any, ...] | None:
    """Name-keyed single-row fetch; row tuple or None."""
    return fetch_one(
        "SELECT id, created_at, updated_at, name, profile_json, summary "
        "FROM mode_profiles WHERE name = ? AND is_test = 0",
        (name,),
    )
def _profile_row_to_dict(row: tuple[Any, ...]) -> dict[str, Any]:
    """Maps a mode_profiles row to dict; JSON-decodes profile_json (malformed -> {})."""
    try:
        profile = json.loads(row[4]) if row[4] else {}
    except json.JSONDecodeError:
        profile = {}
    return {
        "id": row[0], "created_at": row[1], "updated_at": row[2], "name": row[3],
        "profile": profile, "summary": row[5],
    }
def _upsert_mode_profile(name: str, profile: dict[str, Any], *, is_test: bool, summary: str) -> dict[str, Any]:
    """Idempotent name-keyed upsert of a mode_profiles row. profile is stored as profile_json."""
    test_flag = reject_legacy_test_write(is_test)
    profile_json = json.dumps(profile, sort_keys=True, ensure_ascii=True)
    clean = {"name": name, "profile_json": profile_json, "summary": summary}
    validate_record("mode_profile", clean)
    assert_redacted({"profile_json": profile_json, "summary": summary})
    updated = now()
    content_hash = utc_text_hash(clean)
    def op(conn: Any, _attempt: int) -> dict[str, Any]:
        row = conn.execute("SELECT id FROM mode_profiles WHERE name = ? AND is_test = 0", (name,)).fetchone()
        if row is not None:
            conn.execute(
                "UPDATE mode_profiles SET updated_at = ?, profile_json = ?, summary = ?, content_hash = ? "
                "WHERE id = ? AND is_test = 0",
                (updated, profile_json, summary, content_hash, row[0]),
            )
            return {"id": row[0], "created": False}
        record_id = new_id("mp")
        conn.execute(
            "INSERT INTO mode_profiles "
            "(id, created_at, updated_at, name, profile_json, summary, content_hash, is_test) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (record_id, updated, updated, name, profile_json, summary, content_hash, test_flag),
        )
        return {"id": record_id, "created": True}

    result = write_tx(op)
    return {"id": result["id"], "created": result["created"], "name": name,
            "profile": profile, "content_hash": content_hash}
def get_mode_profile(name: str) -> dict[str, Any]:
    """Read API for other components (the policy lane consumes this NEXT wave).

    Returns ``{permission_mode, designated_write_roots (normalized repo-relative list), updated_at,
    name, summary}`` for the named profile. The 'plan' profile seeds its defaults (AI/work, AI/generation
    that exist) on first read if absent (idempotent). A non-'plan' name with no row returns
    ``permission_mode=None`` + an empty roots list (the caller decides the fallback). designated_write_roots
    is exactly what was stored at ``set`` time (already root-validated + normalized)."""
    row = _fetch_mode_profile_row(name)
    if row is None:
        if name == "plan":
            roots = [root for root in _DEFAULT_PLAN_ROOTS if (REPO_ROOT / root).is_dir()]
            return {
                "name": "plan",
                "permission_mode": "plan",
                "designated_write_roots": roots,
                "updated_at": None,
                "summary": "Default read/plan write roots.",
            }
        return {"name": name, "permission_mode": None, "designated_write_roots": [], "updated_at": None}
    data = _profile_row_to_dict(row)
    profile = data["profile"]
    roots = profile.get("designated_write_roots")
    return {
        "name": name,
        "permission_mode": profile.get("permission_mode"),
        "designated_write_roots": roots if isinstance(roots, list) else [],
        "updated_at": data["updated_at"],
        "summary": data["summary"],
    }
def mode_profile(args: Any) -> dict[str, Any]:
    """C6: manage owner mode profiles. --action list | show --name <n> | set --name <n> --payload-json-file.

    v1 payload: {"permission_mode": "plan", "designated_write_roots": ["AI/work", "AI/generation"]}. The
    'plan' profile's defaults seed on first list/show if absent (idempotent). set validates the roots (must
    exist under the repo, no traversal/junction escape, never AI/db) then upserts by name."""
    action = (getattr(args, "action", None) or "list").strip().lower()
    is_test = bool(product_row_flag(args))

    if action == "list":
        rows = fetch_all(
            "SELECT id, created_at, updated_at, name, profile_json, summary "
            "FROM mode_profiles WHERE is_test = 0 ORDER BY name"
        )
        profiles = []
        for row in rows:
            data = _profile_row_to_dict(row)
            roots = data["profile"].get("designated_write_roots", [])
            roots = roots if isinstance(roots, list) else []
            profiles.append({
                "name": data["name"], "permission_mode": data["profile"].get("permission_mode"),
                "designated_write_roots": roots,
                "updated_at": data["updated_at"], "summary": data["summary"],
            })
        if not any(profile["name"] == "plan" for profile in profiles):
            profiles.append(get_mode_profile("plan"))
            profiles.sort(key=lambda profile: str(profile["name"]))
        return {"status": "OK", "count": len(profiles), "profiles": profiles}

    name = getattr(args, "name", None)
    if not name:
        raise KaizenDenied(
            "DENIED_MODE_PROFILE_NAME_REQUIRED",
            {"required_action": "resubmit with --name (the profile name, e.g. plan)"},
            exit_code=2,
        )

    if action == "show":
        row = _fetch_mode_profile_row(name)
        if row is None:
            if name == "plan":
                return {"status": "OK", "profile": get_mode_profile("plan")}
            raise KaizenDenied(
                "DENIED_MODE_PROFILE_NOT_FOUND",
                {"name": name, "required_action": "seed it with C6 --action set, or list existing profiles"},
                exit_code=1,
            )
        data = _profile_row_to_dict(row)
        roots = data["profile"].get("designated_write_roots", [])
        roots = roots if isinstance(roots, list) else []
        return {"status": "OK", "profile": {
            "name": data["name"], "permission_mode": data["profile"].get("permission_mode"),
            "designated_write_roots": roots,
            "updated_at": data["updated_at"], "summary": data["summary"],
        }}

    if action == "set":
        payload = _payload(args)
        permission_mode = (payload.get("permission_mode") or "").strip().lower()
        if permission_mode not in PERMISSION_MODES:
            raise KaizenDenied(
                "DENIED_PERMISSION_MODE_INVALID",
                {"permission_mode": permission_mode, "allowed": list(PERMISSION_MODES),
                 "required_action": "payload permission_mode must be plan|ask|agent|full"},
                exit_code=2,
            )
        roots = _validate_designated_roots(payload.get("designated_write_roots", []))
        summary = _text(args, "summary", payload.get("summary", "")) or f"Mode profile {name}."
        profile = {"permission_mode": permission_mode, "designated_write_roots": roots}
        result = _upsert_mode_profile(name, profile, is_test=is_test, summary=summary)
        return {"status": "OK", **result}

    raise KaizenDenied(
        "DENIED_MODE_PROFILE_ACTION",
        {"action": action, "allowed": ["list", "show", "set"],
         "required_action": "use --action list|show|set"},
        exit_code=2,
    )
