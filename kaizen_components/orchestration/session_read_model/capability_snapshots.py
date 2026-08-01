"""Bounded top-level function fragments for kaizen_components.orchestration.session_reads."""

from __future__ import annotations

from typing import Any, Callable

from ..session_reads_support import (
    Mapping,
    _CAPABILITY_ENGINE_ORDER,
    _PROVIDER_TARGET_SPECS,
    read_active_pointer,
    read_managed_ollama_models,
    shutil,
)
from .session_queries import (
    _db_exists,
)
def _offline_provider_targets(
    engines: list[dict[str, Any]],
    persisted_targets: Mapping[str, Mapping[str, Any]] | None = None,
    *,
    which: Callable[[str], str | None] = shutil.which,
    active_pointer: Callable[[str], Any] = read_active_pointer,
    managed_ollama_models: Callable[[], list[str]] = read_managed_ollama_models,
) -> list[dict[str, Any]]:
    """Project six non-drivable surfaces, retaining exact last-known catalogs without launching providers."""

    by_engine = {
        item.get("id"): item for item in engines if isinstance(item, Mapping)
    }
    exact_targets = persisted_targets if isinstance(persisted_targets, Mapping) else {}
    ollama_models: list[str] | None = None
    targets: list[dict[str, Any]] = []
    for target_id, label, engine_id, provider_id, transport_id in _PROVIDER_TARGET_SPECS:
        engine = by_engine.get(engine_id) or {}
        exact = exact_targets.get(transport_id)
        exact = exact if isinstance(exact, Mapping) and exact.get("transport_id") == transport_id else None
        source = exact or engine
        models = [
            dict(model) for model in source.get("models", [])
            if isinstance(model, Mapping) and (
                exact is not None or engine.get("model_catalog_transport_id") == transport_id
            )
        ]
        candidate = source.get("default_model")
        default_model = (
            candidate
            if isinstance(candidate, str)
            and any(model.get("id") == candidate for model in models)
            else None
        )
        if target_id in ("codex_extension", "claude_code_extension"):
            last_known = exact is not None
            targets.append({
                "id": target_id, "label": label, "engine_id": engine_id,
                "provider_id": provider_id, "transport_id": transport_id,
                "detected": last_known,
                "provider_default_preflight": False,
                "availability": {
                    "state": "degraded" if last_known else "unavailable",
                    "code": (
                        "PROVIDER_EXTENSION_LAST_KNOWN"
                        if last_known else "DENIED_EXTENSION_RUNTIME_UNREGISTERED"
                    ),
                    "message": (
                        f"{label} was detected by the last provider discovery; live window registration is pending."
                        if last_known else f"{label} requires a live window registration."
                    ),
                },
                "observation": {
                    "state": "unavailable",
                    "code": "DENIED_EXTENSION_RUNTIME_UNREGISTERED",
                    "message": (
                        f"{label} was detected previously, but visible capture requires a live window registration."
                        if last_known else f"{label} visible capture requires a live window registration."
                    ),
                },
                "drivable": False,
                "auth_modes": list(source.get("auth_modes") or []),
                "permission_modes": list(source.get("permission_modes") or []),
                "models": models, "default_model": default_model,
            })
            continue
        if target_id in ("codex_cli", "claude_cli"):
            detected = which("codex" if target_id == "codex_cli" else "claude") is not None
            availability = {
                "state": "available" if detected else "unavailable",
                "code": "PROVIDER_CLI_DETECTED" if detected else "DENIED_CLI_UNAVAILABLE",
                "message": (
                    f"{label} is detected; start Agent Kaizen to drive it."
                    if detected else f"{label} was not detected on PATH."
                ),
            }
            if exact is None and not detected:
                models = []
                default_model = None
            targets.append({
                "id": target_id, "label": label, "engine_id": engine_id,
                "provider_id": provider_id, "transport_id": transport_id,
                "detected": detected,
                "provider_default_preflight": False,
                "availability": availability,
                "observation": {
                    "state": "unavailable",
                    "code": "DENIED_OBSERVE_CAPTURE_UNAVAILABLE",
                    "message": "A PATH match alone does not prove a live provider-visible capture channel.",
                },
                "drivable": False,
                "auth_modes": list(source.get("auth_modes") or []),
                "permission_modes": list(source.get("permission_modes") or []),
                "models": models,
                "default_model": default_model,
            })
            continue
        if target_id == "transformers":
            availability = dict(source.get("availability") or {
                "state": "unavailable",
                "code": "DENIED_TRANSFORMERS_RUNTIME_UNAVAILABLE",
                "message": "No persisted Transformers model catalog is available.",
            })
            drivable = bool(exact is not None and source.get("drivable") is True and models
                            and availability.get("state") == "available")
            targets.append({
                "id": target_id, "label": label, "engine_id": engine_id,
                "provider_id": provider_id, "transport_id": transport_id,
                "detected": exact is not None,
                "provider_default_preflight": False,
                "availability": availability,
                "observation": {
                    "state": "unavailable", "code": "DENIED_OBSERVE_NOT_APPLICABLE",
                    "message": "In-process local runtimes use governed direct transport.",
                },
                "drivable": drivable,
                "auth_modes": list(source.get("auth_modes") or ["none"]),
                "permission_modes": list(source.get("permission_modes") or []),
                "models": models, "default_model": default_model,
            })
            continue
        platform_id = "ollama" if target_id == "ollama" else "openai_compatible"
        pointer = active_pointer(platform_id)
        if exact is None:
            if target_id == "ollama":
                if ollama_models is None:
                    ollama_models = managed_ollama_models()
                models = [
                    {"id": model_id, "label": model_id, "reasoning_efforts": []}
                    for model_id in ollama_models
                ]
            else:
                models = []
            default_model = None
        targets.append({
            "id": target_id, "label": label, "engine_id": engine_id,
            "provider_id": provider_id, "transport_id": transport_id,
            "detected": pointer is not None,
            "provider_default_preflight": False,
            "availability": {
                "state": "degraded" if pointer is not None else "unavailable",
                "code": (
                    "PROVIDER_RUNTIME_SELECTED"
                    if pointer is not None else "DENIED_LOCAL_RUNTIME_NOT_MANAGED"
                ),
                "message": (
                    f"{label} is selected; start the runtime if needed, then Discover providers."
                    if pointer is not None else f"No DEVROOT-managed {label} runtime is selected."
                ),
            },
            "observation": {
                "state": "unavailable",
                "code": "DENIED_OBSERVE_NOT_APPLICABLE",
                "message": "Local runtimes use governed direct transport.",
            },
            "drivable": False,
            "auth_modes": list(source.get("auth_modes") or ["none"]),
            "permission_modes": list(source.get("permission_modes") or []),
            "models": models, "default_model": default_model,
        })
    return targets
def _validate_workspace_root(workspace_root: Any) -> dict[str, Any] | None:
    """C9 shape: a nonempty bounded ``workspace_root`` string is required. ``None`` means valid."""
    if not isinstance(workspace_root, str) or not workspace_root.strip() or len(workspace_root) > 4096 or "\x00" in workspace_root:
        return {
            "status": "DENIED",
            "code": "DENIED_CAPABILITY_WORKSPACE_ROOT",
            "required_action": "provide --workspace-root as a bounded nonempty absolute path",
        }
    return None
def capability_snapshot_read(args: dict[str, Any]) -> dict[str, Any]:
    """Return the persisted capability catalog in the ``session/capabilities`` wire shape from a pure DB read
    (C9, zero processes; ARC-039 / ARC-023).

    Contract: the SAME wire shape the loopback ``session/capabilities`` handler serves --
    ``{"status": "OK", "engines": [...], "workspace_targeting": {...}}`` -- so the extension hydrates the
    composer identically from the daemon or from this daemon-less read after any reinstall/reload. Engines are
    ordered ``local_llm, codex, claude`` (the daemon hydration order) and each carries its recorded
    ``probed_at`` so the UIX-035 age label and UIX-022 welcome hydration work from either source. Only engines
    with a persisted snapshot are emitted -- no pending/placeholder rows are invented here (there is no daemon
    to probe them), and NO engine is marked available-for-send beyond what the snapshot recorded (truthful
    availability, UIX-034; Send still requires the live engine path). The workspace-root key is casing-normalized
    (a ``d:\\`` activation finds a ``D:\\``-probed row). A missing DB file, or a workspace with no snapshot yet,
    yields an OK response with an empty ``engines`` list WITHOUT initializing a DB (a zero-process read must not
    create one). Inputs: ``args`` (``{workspace_root}``). Output: the capabilities response dict, or the
    validation denial. State: none. Failure: a record-plane read fault surfaces the mapped error shape.
    """
    from ... import capability_snapshots

    workspace_root = args.get("workspace_root")
    denial = _validate_workspace_root(workspace_root)
    if denial is not None:
        return denial
    targeting = {"available": True, "workspace_root": workspace_root}
    # An absent DB means no snapshot has ever been persisted; return the empty-catalog OK shape without letting
    # a read initialize a DB on the missing-file branch (zero-process read invariant), byte-indistinguishable
    # from an initialized-but-empty workspace.
    if not _db_exists():
        return {
            "status": "OK", "engines": [],
            "provider_targets": _offline_provider_targets([]),
            "workspace_targeting": targeting,
        }
    try:
        persisted = capability_snapshots.read_snapshots(str(workspace_root))
    except Exception:  # noqa: BLE001 -- a record-plane fault surfaces a mapped error, never a raw traceback
        return {
            "status": "ERROR",
            "code": "ERROR_CAPABILITY_SNAPSHOT_READ",
            "required_action": "run K1 integrity before relying on the persisted capability snapshot",
        }
    target_entry = persisted.get(capability_snapshots.PROVIDER_TARGET_SNAPSHOT_ID)
    target_snapshot = target_entry.get("snapshot") if isinstance(target_entry, Mapping) else None
    persisted_targets = capability_snapshots.parse_provider_target_snapshot(target_snapshot) or {}
    engines: list[dict[str, Any]] = []
    for engine_id in _CAPABILITY_ENGINE_ORDER:
        entry = persisted.get(engine_id)
        snapshot = entry.get("snapshot") if isinstance(entry, Mapping) else None
        if not isinstance(snapshot, Mapping):
            continue
        descriptor = dict(snapshot)
        if entry.get("probed_at"):
            descriptor["probed_at"] = entry["probed_at"]
        engines.append(descriptor)
    return {
        "status": "OK", "engines": engines,
        "provider_targets": _offline_provider_targets(engines, persisted_targets),
        "workspace_targeting": targeting,
    }
