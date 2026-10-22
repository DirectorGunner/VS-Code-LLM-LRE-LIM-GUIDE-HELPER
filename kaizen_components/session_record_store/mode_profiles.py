"""Owner mode profiles: list, show, and set, with the default plan profile seeded on first read."""

from __future__ import annotations

from typing import Any

from kaizen_components.json_text import json_text
from kaizen_components.language_text import flag, word

from ..session_records_support import (
    DATA_ROOT,
    DB_PATH,
    KaizenDenied,
    PERMISSION_MODES,
    _DEFAULT_PLAN_ROOTS,
    assert_redacted,
    fetch_all,
    fetch_one,
    json,
    new_id,
    now,
    path_in_root,
    utc_text_hash,
    validate_record,
    write_tx,
)
from .session_lifecycle import (
    _payload,
    _text,
)
def _validate_designated_roots(roots: Any) -> list[str]:
    """Validate + normalize a designated_write_roots list (the mode profile root rules, applied at set time).

    Each root must be a data-root-relative string that resolves (dereferencing junctions/symlinks via
    .resolve()) to an EXISTING directory strictly under DATA_ROOT and not under its db folder. Returns the
    normalized (data-root-relative, forward-slash) list; raises KaizenDenied on the first violation. An
    empty list is valid (read-only Plan)."""
    if not isinstance(roots, list):
        raise KaizenDenied(
            "DENIED_MODE_PROFILE_ROOTS",
            {"required_action": word('runtime.manage.profile.roots_shape')},
            exit_code=2,
        )
    db_resolved = DB_PATH.parent.resolve()
    data_resolved = DATA_ROOT.resolve()
    normalized: list[str] = []
    for raw in roots:
        if not isinstance(raw, str) or not raw.strip():
            raise KaizenDenied(
                "DENIED_MODE_PROFILE_ROOTS",
                {"root": raw, "required_action": word('runtime.manage.profile.root_empty')},
                exit_code=2,
            )
        candidate = (DATA_ROOT / raw).resolve()
        # path_in_root (assert_under with .resolve()) rejects ../ traversal AND a junction/symlink whose
        # target leaves the data root, the resolved path must stay under DATA_ROOT.
        if not path_in_root(DATA_ROOT, candidate) or candidate == data_resolved:
            raise KaizenDenied(
                "DENIED_MODE_PROFILE_ROOT_ESCAPE",
                {"root": raw, "resolved": str(candidate),
                 "required_action": word('runtime.manage.profile.root_escape')},
                exit_code=2,
            )
        if candidate == db_resolved or db_resolved in candidate.parents:
            raise KaizenDenied(
                "DENIED_MODE_PROFILE_ROOT_PROTECTED",
                {"root": raw, "required_action": word('runtime.manage.profile.root_database')},
                exit_code=2,
            )
        if not candidate.is_dir():
            raise KaizenDenied(
                "DENIED_MODE_PROFILE_ROOT_MISSING",
                {"root": raw, "resolved": str(candidate),
                 "required_action": word('runtime.manage.profile.root_missing')},
                exit_code=2,
            )
        rel = candidate.relative_to(data_resolved).as_posix()
        if rel not in normalized:
            normalized.append(rel)
    return normalized
def _seed_default_plan() -> dict[str, Any]:
    """Seed the default Plan profile (permission_mode=plan, designated_write_roots=work+generation
    that exist) when no 'plan' row exists yet. Idempotent: a no-op once the row is present. Returns the
    stored profile dict."""
    existing = _fetch_mode_profile_row("plan")
    if existing is not None:
        return _profile_row_to_dict(existing)
    seed_roots = [r for r in _DEFAULT_PLAN_ROOTS if (DATA_ROOT / r).is_dir()]
    profile = {"permission_mode": "plan", "designated_write_roots": seed_roots}
    return _upsert_mode_profile("plan", profile, summary="Default read/plan write roots.")
def _fetch_mode_profile_row(name: str) -> tuple[Any, ...] | None:
    """Name-keyed single-row fetch; row tuple or None."""
    return fetch_one(
        "SELECT id, created_at, updated_at, name, profile_json, summary "
        "FROM mode_profiles WHERE name = ?",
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
def _upsert_mode_profile(name: str, profile: dict[str, Any], *, summary: str) -> dict[str, Any]:
    """Idempotent name-keyed upsert of a mode_profiles row. profile is stored as profile_json."""
    profile_json = json_text(profile, sort_keys=True)
    clean = {"name": name, "profile_json": profile_json, "summary": summary}
    validate_record("mode_profile", clean)
    assert_redacted({"profile_json": profile_json, "summary": summary})
    updated = now()
    content_hash = utc_text_hash(clean)
    def op(conn: Any, _attempt: int) -> dict[str, Any]:
        row = conn.execute("SELECT id FROM mode_profiles WHERE name = ?", (name,)).fetchone()
        if row is not None:
            conn.execute(
                "UPDATE mode_profiles SET updated_at = ?, profile_json = ?, summary = ?, content_hash = ? "
                "WHERE id = ?",
                (updated, profile_json, summary, content_hash, row[0]),
            )
            return {"id": row[0], "created": False}
        record_id = new_id("mp")
        conn.execute(
            "INSERT INTO mode_profiles "
            "(id, created_at, updated_at, name, profile_json, summary, content_hash) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (record_id, updated, updated, name, profile_json, summary, content_hash),
        )
        return {"id": record_id, "created": True}

    result = write_tx(op)
    return {"id": result["id"], "created": result["created"], "name": name,
            "profile": profile, "content_hash": content_hash}
def get_mode_profile(name: str) -> dict[str, Any]:
    """Read API for other components (the policy lane consumes this NEXT wave).

    Returns ``{permission_mode, designated_write_roots (normalized data-root-relative list), updated_at,
    name, summary}`` for the named profile. The 'plan' profile seeds its defaults (work, generation
    that exist) on first read if absent (idempotent). A non-'plan' name with no row returns
    ``permission_mode=None`` + an empty roots list (the caller decides the fallback). designated_write_roots
    is exactly what was stored at ``set`` time (already root-validated + normalized)."""
    row = _fetch_mode_profile_row(name)
    if row is None:
        if name == "plan":
            roots = [root for root in _DEFAULT_PLAN_ROOTS if (DATA_ROOT / root).is_dir()]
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
def mode_profile(args: Any, *, prepared_payload: dict | None = None) -> dict[str, Any]:
    """Manage owner mode profiles: list, show one by name, or set one from a payload file.

    Payload: {"permission_mode": "plan", "designated_write_roots": ["work", "generation"]}. The
    'plan' profile's defaults seed on first list/show if absent (idempotent). set validates the roots (must
    exist under the data root, no traversal/junction escape, never db) then upserts by name."""
    action = (getattr(args, "action", None) or "list").strip().lower()

    if action == "list":
        rows = fetch_all(
            "SELECT id, created_at, updated_at, name, profile_json, summary "
            "FROM mode_profiles ORDER BY name"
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
            {"required_action": word('runtime.manage.profile.name_required', flag_input_json=flag('--input_json'))},
            exit_code=2,
        )

    if action == "show":
        row = _fetch_mode_profile_row(name)
        if row is None:
            if name == "plan":
                return {"status": "OK", "profile": get_mode_profile("plan")}
            raise KaizenDenied(
                "DENIED_MODE_PROFILE_NOT_FOUND",
                {"name": name, "required_action": word('runtime.manage.profile.profile_missing', flag_input_json=flag('--input_json'))},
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
        payload = _payload(args) if prepared_payload is None else prepared_payload
        permission_mode = (payload.get("permission_mode") or "").strip().lower()
        if permission_mode not in PERMISSION_MODES:
            raise KaizenDenied(
                "DENIED_PERMISSION_MODE_INVALID",
                {"permission_mode": permission_mode, "allowed": list(PERMISSION_MODES),
                 "required_action": word('runtime.manage.profile.permission_mode')},
                exit_code=2,
            )
        roots = _validate_designated_roots(payload.get("designated_write_roots", []))
        summary = _text(args, "summary", payload.get("summary", "")) or f"Mode profile {name}."
        profile = {"permission_mode": permission_mode, "designated_write_roots": roots}
        result = _upsert_mode_profile(name, profile, summary=summary)
        return {"status": "OK", **result}

    raise KaizenDenied(
        "DENIED_MODE_PROFILE_ACTION",
        {"action": action, "allowed": ["list", "show", "set"],
         "required_action": word('runtime.manage.profile.action', flag_input_json=flag('--input_json'))},
        exit_code=2,
    )
