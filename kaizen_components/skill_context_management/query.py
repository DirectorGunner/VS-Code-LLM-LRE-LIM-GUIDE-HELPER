"""Bounded skill_context implementation functions."""

from __future__ import annotations

from ..skill_context_support import (
    KaizenDenied,
    Path,
    _QUERY_STOPWORDS,
    _WORDS,
    hashlib,
    json,
    validate_skill_package,
)
from .inventory import (
    _discover_snapshot,
    _query_host,
    _store_root,
)
from .planning import (
    _current_rows,
)
def _live_skill(root: Path, relpath: str) -> tuple[Path | None, str, bytes | None]:
    """Read one contained SKILL.md once and return its path, hash/status, and exact bytes."""
    candidate = (root / Path(relpath)).resolve(strict=False)
    if candidate != root and root not in candidate.parents:
        return None, "outside_store", None
    if not candidate.is_file():
        return None, "missing", None
    try:
        body = candidate.read_bytes()
    except OSError:
        return None, "unreadable", None
    return candidate, hashlib.sha256(body).hexdigest(), body


def _score(query: str, name: str, description: str, covers: list[str]) -> int:
    phrase = query.casefold().strip()
    name_text = name.casefold()
    covers_text = " ".join(covers).casefold()
    description_text = description.casefold()
    tokens = set(_WORDS.findall(phrase)) - _QUERY_STOPWORDS
    name_tokens = set(_WORDS.findall(name_text))
    score = 100 if phrase == name_text else 0
    if name_tokens and name_tokens <= tokens:
        score += 40
    for token in tokens:
        if token in name_tokens:
            score += 12
        if token in set(_WORDS.findall(covers_text)):
            score += 6
        if token in set(_WORDS.findall(description_text)):
            score += 2
    return score


def context_query(args: Any) -> dict[str, Any]:
    """SK7: return host-eligible live SKILL.md context without bypassing host policy."""
    query = str(getattr(args, "query", None) or "").strip()
    if not query:
        raise KaizenDenied(
            "DENIED_SKILL_CONTEXT_QUERY_REQUIRED",
            {"required_action": "pass --query describing the current task intent"},
            exit_code=2,
        )
    try:
        limit = int(getattr(args, "limit", None) if getattr(args, "limit", None) is not None else 5)
    except (TypeError, ValueError) as error:
        raise KaizenDenied(
            "DENIED_SKILL_CONTEXT_LIMIT_INVALID",
            {"required_action": "pass --limit as an integer from 0 through 50"},
            exit_code=2,
        ) from error
    if limit < 0 or limit > 50:
        raise KaizenDenied(
            "DENIED_SKILL_CONTEXT_LIMIT_INVALID",
            {"limit": limit, "required_action": "pass --limit from 0 through 50"},
            exit_code=2,
        )
    host = _query_host(args)
    try:
        root = _store_root(args)
        sync, contexts, surfaces = _current_rows()
    except KaizenDenied as error:
        if error.code not in {
            "DENIED_SKILL_STORE_NOT_FOUND",
            "DENIED_SKILL_CONTEXT_SCHEMA_REQUIRED",
            "DENIED_SKILL_CONTEXT_INTEGRITY",
        }:
            raise
        return {
            "status": "OK",
            "available": False,
            "current": False,
            "query": query,
            "host": host,
            "count": 0,
            "matches": [],
            "reason": error.code,
            "required_action": error.fields.get("required_action"),
        }
    if sync is None:
        return {
            "status": "OK",
            "available": False,
            "current": False,
            "query": query,
            "host": host,
            "count": 0,
            "matches": [],
            "reason": "no_applied_snapshot",
            "required_action": "run SK6 --action plan, review it, then apply the confirmed snapshot",
        }

    stored_hosts = tuple(json.loads(sync[8]))
    if host not in stored_hosts:
        return {
            "status": "OK",
            "available": False,
            "current": False,
            "query": query,
            "host": host,
            "count": 0,
            "matches": [],
            "reason": "host_not_synced",
            "required_action": "apply a freshly reviewed SK6 snapshot that includes this host",
        }
    try:
        live_records, orphan_surfaces, _surface_conflicts, live_inventory_hash = _discover_snapshot(
            root, stored_hosts
        )
    except KaizenDenied as error:
        if error.code not in {"DENIED_SKILL_CONTEXT_SCAN_INCOMPLETE", "DENIED_SKILL_CONTEXT_POLICY_INVALID"}:
            raise
        return {
            "status": "OK",
            "available": False,
            "current": False,
            "query": query,
            "host": host,
            "count": 0,
            "matches": [],
            "reason": error.code,
            "required_action": error.fields.get("required_action"),
        }

    matches: list[dict[str, Any]] = []
    excluded: list[dict[str, str]] = []
    observed_drift = False
    live_by_name = {record["name"]: record for record in live_records}
    stored_surfaces = {
        (context_id, surface_host): {
            "surface_relpath": relpath,
            "path_kind": path_kind,
            "validation_status": validation_status,
            "policy_state": policy_state,
        }
        for context_id, surface_host, relpath, path_kind, validation_status, policy_state, _hash in surfaces
    }
    for row in contexts:
        (
            context_id,
            name,
            description,
            covers_json,
            relpath,
            expected_hash,
            package_hash,
            validation,
            _validation_errors_json,
            stored_publication,
            stored_publication_reason,
            _content_hash,
        ) = row
        covers = json.loads(covers_json)
        score = _score(query, name, description, covers)
        if score <= 0:
            continue
        live = live_by_name.get(name)
        publication = live["publication_status"] if live is not None else stored_publication
        publication_reason = live["publication_reason"] if live is not None else stored_publication_reason

        def exclude(reason: str) -> None:
            excluded.append(
                {
                    "name": name,
                    "reason": reason,
                    "publication_status": publication,
                    "publication_reason": publication_reason,
                }
            )

        if live is None:
            observed_drift = True
            exclude("missing_package")
            continue
        live_surface = next((surface for surface in live["surfaces"] if surface["host"] == host), None)
        stored_surface = stored_surfaces.get((context_id, host))
        if live_surface is None or stored_surface is None:
            observed_drift = True
            exclude("surface_not_snapshotted")
            continue
        if live_surface["validation_status"] != "correct":
            exclude(f"surface_{live_surface['validation_status']}")
            continue
        if live_surface["policy_state"] != "on":
            exclude(f"policy_{live_surface['policy_state'].replace('-', '_')}")
            continue
        if any(
            stored_surface[field] != live_surface[field]
            for field in ("surface_relpath", "path_kind", "validation_status")
        ):
            observed_drift = True
            exclude("stale_surface")
            continue
        if stored_surface["policy_state"] != live_surface["policy_state"]:
            observed_drift = True
            exclude("stale_policy")
            continue
        if validation != "valid" or live["validation_status"] != "valid":
            exclude("invalid")
            continue
        path, observed, body = _live_skill(root, relpath)
        if path is None:
            observed_drift = True
            exclude(observed)
            continue
        live_package = validate_skill_package(path.parent)
        if observed != expected_hash:
            observed_drift = True
            exclude("stale_skill")
            continue
        if live_package.get("package_sha256") != package_hash:
            observed_drift = True
            exclude("stale_package")
            continue
        if live_package.get("valid") is not True:
            exclude("invalid")
            continue
        try:
            context = (body or b"").decode("utf-8-sig")
        except UnicodeDecodeError:
            exclude("invalid")
            continue
        matches.append(
            {
                "name": name,
                "description": description,
                "covers": covers,
                "score": score,
                "skill_sha256": expected_hash,
                "skill_md_relpath": relpath,
                "host": host,
                "policy_state": live_surface["policy_state"],
                "publication_status": publication,
                "publication_reason": publication_reason,
                "context": context,
            }
        )
    matches.sort(key=lambda item: (-item["score"], item["name"].casefold()))
    matches = matches[:limit]
    return {
        "status": "OK",
        "available": True,
        "current": live_inventory_hash == sync[5] and not orphan_surfaces and not observed_drift,
        "query": query,
        "host": host,
        "sync_id": sync[0],
        "count": len(matches),
        "matches": matches,
        "excluded": excluded,
    }


