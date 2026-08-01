"""ARC-044 local-model catalog reconciliation without a daemon or model runtime."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import stat
from pathlib import Path
from typing import Any, Iterable, Mapping

from . import capability_snapshots
from .db import now

_MAX_JSON_BYTES = 2 * 1024 * 1024
_MAX_FILES = 4096
_MAX_MODELS = 256
_MAX_LOCATIONS = 32
_SHA256_DIGEST = re.compile(r"^sha256:[0-9a-f]{64}$")
_LOCAL_TARGETS = {
    "ollama": ("ollama", "ollama", "Ollama (DEVROOT managed)"),
    "llama_cpp": ("llama-cpp", "openai_compatible", "llama.cpp (DEVROOT managed)"),
    "transformers": ("transformers", "transformers", "Transformers (DEVROOT models)"),
}
_TARGET_BY_TRANSPORT = {transport: target for target, (transport, _descriptor, _label) in _LOCAL_TARGETS.items()}


class CatalogError(ValueError):
    """A bounded local-catalog validation failure."""


def resolve_devroot(repo_root: Path | None = None) -> Path:
    """Resolve DEVROOT without consulting PATH or starting any process."""

    raw = os.environ.get("DEVROOT", "").strip()
    candidate = Path(raw) if raw else (repo_root or Path(__file__).resolve().parents[1]).resolve().parent
    if not candidate.is_absolute():
        raise CatalogError("DEVROOT must be absolute")
    return candidate.resolve(strict=True)


def _is_reparse(path: Path) -> bool:
    info = path.lstat()
    return path.is_symlink() or bool(getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _physical_dir(path: Path) -> Path:
    if _is_reparse(path) or not path.is_dir():
        raise CatalogError(f"not a physical directory: {path}")
    resolved = path.resolve(strict=True)
    if resolved != path.resolve():
        raise CatalogError(f"directory identity changed: {path}")
    return resolved


def _physical_file(path: Path, root: Path | None = None) -> Path:
    if _is_reparse(path) or not path.is_file():
        raise CatalogError(f"not a physical file: {path}")
    resolved = path.resolve(strict=True)
    if root is not None:
        try:
            resolved.relative_to(root)
        except ValueError as error:
            raise CatalogError(f"file escaped catalog root: {path}") from error
    return resolved


def _read_json(path: Path, root: Path | None = None) -> Mapping[str, Any]:
    physical = _physical_file(path, root)
    size = physical.stat().st_size
    if size <= 1 or size > _MAX_JSON_BYTES:
        raise CatalogError(f"JSON file is outside the bounded size: {path}")
    value = json.loads(physical.read_text(encoding="utf-8"))
    if not isinstance(value, Mapping):
        raise CatalogError(f"JSON root is not an object: {path}")
    return value


def _walk_files(root: Path, suffix: str | None = None) -> Iterable[Path]:
    """Walk physical directories only, with a hard file-count ceiling."""

    if not root.exists():
        return
    root = _physical_dir(root)
    stack = [root]
    seen = 0
    while stack:
        directory = stack.pop()
        with os.scandir(directory) as entries:
            for entry in entries:
                path = Path(entry.path)
                try:
                    if entry.is_dir(follow_symlinks=False):
                        if not _is_reparse(path):
                            stack.append(path)
                    elif entry.is_file(follow_symlinks=False):
                        seen += 1
                        if seen > _MAX_FILES:
                            raise CatalogError(f"catalog exceeds {_MAX_FILES} files: {root}")
                        if suffix is None or path.name.casefold().endswith(suffix.casefold()):
                            yield path
                except OSError:
                    continue


def _availability(state: str, code: str, message: str) -> dict[str, str]:
    return {"state": state, "code": code, "message": message}


def _model(
    model_id: str,
    storage_kind: str,
    runtime_ids: list[str],
    locations: list[Path],
    checked_at: str,
    availability: Mapping[str, str],
    *,
    compatibility: str = "chat",
    source_ref: str | None = None,
) -> dict[str, Any]:
    return {
        "id": model_id,
        "label": model_id,
        "reasoning_efforts": [],
        "storage_kind": storage_kind,
        "runtime_ids": runtime_ids,
        "locations": [str(path) for path in locations[:_MAX_LOCATIONS]],
        "checked_at": checked_at,
        "compatibility": compatibility,
        "availability": dict(availability),
        **({"source_ref": source_ref} if source_ref else {}),
    }


def _ollama_model(model_root: Path, manifest: Path, model_id: str, checked_at: str) -> dict[str, Any]:
    """Validate one exact Ollama manifest and every referenced blob."""

    physical_root = _physical_dir(model_root)
    manifests = model_root / "manifests"
    blobs = model_root / "blobs"
    physical_manifests = _physical_dir(manifests)
    physical_manifest = _physical_file(manifest, physical_root)
    relative = physical_manifest.relative_to(physical_manifests)
    if len(relative.parts) < 2 or f"{'/'.join(relative.parts[:-1])}:{relative.parts[-1]}" != model_id:
        raise CatalogError("selected Ollama manifest does not match the persisted model id")
    blob_paths: list[Path] = []
    try:
        payload = _read_json(physical_manifest, physical_root)
        references = [payload.get("config"), *(payload.get("layers") or [])]
        for reference in references:
            digest = reference.get("digest") if isinstance(reference, Mapping) else None
            if not isinstance(digest, str) or _SHA256_DIGEST.fullmatch(digest) is None:
                raise CatalogError("Ollama manifest has an invalid digest")
            blob = blobs / digest.replace(":", "-")
            blob_paths.append(blob)
            physical = _physical_file(blob, physical_root)
            expected = reference.get("size") if isinstance(reference, Mapping) else None
            if not isinstance(expected, int) or expected < 0 or physical.stat().st_size != expected:
                raise CatalogError("Ollama blob size does not match its manifest")
        availability = _availability("available", "MODEL_ASSET_AVAILABLE", "All Ollama manifest blobs are present.")
    except (CatalogError, OSError, ValueError, json.JSONDecodeError) as error:
        availability = _availability("unavailable", "DENIED_MODEL_ASSET_INVALID", str(error)[:256])
    return _model(
        model_id, "ollama_manifest", ["ollama"], [physical_manifest, *blob_paths], checked_at,
        availability, source_ref=model_id,
    )


def _ollama_models(devroot: Path, checked_at: str) -> list[dict[str, Any]]:
    model_root = devroot / "Ollama" / "models"
    manifests = model_root / "manifests"
    if not manifests.exists():
        return []
    results: list[dict[str, Any]] = []
    for manifest in _walk_files(manifests):
        relative = manifest.relative_to(manifests)
        if len(relative.parts) < 2:
            continue
        model_id = f"{'/'.join(relative.parts[:-1])}:{relative.parts[-1]}"
        try:
            results.append(_ollama_model(model_root, manifest, model_id, checked_at))
        except (CatalogError, OSError, ValueError, json.JSONDecodeError):
            continue
        if len(results) >= _MAX_MODELS:
            break
    return sorted(results, key=lambda item: item["id"].casefold())


def _gguf_models(devroot: Path, checked_at: str) -> list[dict[str, Any]]:
    model_root = devroot / "models"
    if not model_root.exists():
        return []
    physical_root = _physical_dir(model_root)
    grouped: dict[str, list[Path]] = {}
    for candidate in _walk_files(model_root, ".gguf"):
        try:
            physical = _physical_file(candidate, physical_root)
            if physical.stat().st_size <= 0:
                continue
        except (CatalogError, OSError):
            continue
        grouped.setdefault(candidate.name, []).append(physical)
    results: list[dict[str, Any]] = []
    for model_id, locations in sorted(grouped.items(), key=lambda item: item[0].casefold()):
        availability = (
            _availability("available", "MODEL_ASSET_AVAILABLE", "The GGUF file is present.")
            if len(locations) == 1 else
            _availability("unavailable", "DENIED_MODEL_LOCATION_AMBIGUOUS", "Multiple GGUF files have the same model id.")
        )
        results.append(_model(model_id, "gguf", ["llama_cpp"], locations, checked_at, availability))
    return results[:_MAX_MODELS]


def _hf_chat_compatible(config: Mapping[str, Any]) -> bool:
    architectures = config.get("architectures")
    if not isinstance(architectures, list):
        return False
    return any(
        isinstance(name, str) and (
            name.endswith("ForCausalLM") or name.endswith("ForConditionalGeneration")
            or name.endswith("ForImageTextToText")
        )
        for name in architectures
    )


def _hf_snapshot_model(snapshot: Path, model_id: str, checked_at: str) -> dict[str, Any]:
    config_path = snapshot / "config.json"
    config = _read_json(config_path, snapshot)
    index_path = snapshot / "model.safetensors.index.json"
    weight_paths: list[Path]
    locations = [snapshot, config_path]
    if index_path.exists():
        index = _read_json(index_path, snapshot)
        weight_map = index.get("weight_map")
        if not isinstance(weight_map, Mapping) or not weight_map:
            raise CatalogError("Safetensors index has no weight map")
        names = sorted({name for name in weight_map.values() if isinstance(name, str) and name})
        if not names:
            raise CatalogError("Safetensors index has no shard names")
        weight_paths = [snapshot / name for name in names]
        locations.append(index_path)
    else:
        weight_paths = sorted(snapshot.glob("*.safetensors"))
    if not weight_paths:
        raise CatalogError("Hugging Face snapshot has no Safetensors weights")
    for weight in weight_paths:
        if _physical_file(weight, snapshot).stat().st_size <= 0:
            raise CatalogError("Safetensors shard is empty")
    tokenizer = next((snapshot / name for name in ("tokenizer.json", "tokenizer_config.json") if (snapshot / name).exists()), None)
    if tokenizer is None:
        raise CatalogError("Hugging Face snapshot has no tokenizer metadata")
    _physical_file(tokenizer, snapshot)
    locations.extend([*weight_paths, tokenizer])
    chat = _hf_chat_compatible(config)
    installed = all(importlib.util.find_spec(name) is not None for name in ("torch", "transformers", "safetensors"))
    runtime_ids = [name for name in ("transformers", "vllm") if importlib.util.find_spec(name) is not None]
    if not chat:
        availability = _availability("unavailable", "DENIED_MODEL_NOT_CHAT_COMPATIBLE", "The model architecture is not a chat-generation architecture.")
    elif not installed:
        availability = _availability("unavailable", "DENIED_TRANSFORMERS_RUNTIME_UNAVAILABLE", "The required Transformers runtime packages are not installed.")
    else:
        availability = _availability("available", "MODEL_ASSET_AVAILABLE", "The local chat snapshot and Transformers runtime are present.")
    return _model(
        model_id, "huggingface_snapshot", runtime_ids, locations, checked_at, availability,
        compatibility="chat" if chat else "non_chat", source_ref=model_id,
    )


def _hf_models(devroot: Path, checked_at: str) -> list[dict[str, Any]]:
    roots = [devroot / "models" / "hub", devroot / "models"]
    repositories: dict[str, Path] = {}
    for root in roots:
        if not root.exists():
            continue
        physical_root = _physical_dir(root)
        for repository in physical_root.glob("models--*--*"):
            try:
                repository = _physical_dir(repository)
            except (CatalogError, OSError):
                continue
            encoded = repository.name.removeprefix("models--")
            parts = encoded.split("--", 1)
            if len(parts) == 2 and all(parts):
                repositories.setdefault(f"{parts[0]}/{parts[1]}", repository)
    results: list[dict[str, Any]] = []
    for model_id, repository in sorted(repositories.items(), key=lambda item: item[0].casefold()):
        snapshots_root = repository / "snapshots"
        candidates: list[Path] = []
        if snapshots_root.exists():
            for candidate in snapshots_root.iterdir():
                try:
                    candidates.append(_physical_dir(candidate))
                except (CatalogError, OSError):
                    continue
        candidates.sort(key=lambda path: path.stat().st_mtime_ns, reverse=True)
        selected: dict[str, Any] | None = None
        last_error: Exception | None = None
        for snapshot in candidates:
            try:
                candidate = _hf_snapshot_model(snapshot, model_id, checked_at)
                selected = candidate
                if candidate["availability"]["code"] != "DENIED_MODEL_ASSET_INVALID":
                    break
            except (CatalogError, OSError, ValueError, json.JSONDecodeError) as error:
                last_error = error
        if selected is None:
            location = candidates[0] if candidates else snapshots_root
            selected = _model(
                model_id, "huggingface_snapshot", [], [location], checked_at,
                _availability("unavailable", "DENIED_MODEL_ASSET_INVALID", str(last_error or "No physical snapshot is present")[:256]),
                compatibility="unknown", source_ref=model_id,
            )
        results.append(selected)
        if len(results) >= _MAX_MODELS:
            break
    return results


def _catalog_hash(devroot: Path, transport_id: str) -> str:
    identity = str(devroot).casefold() if os.name == "nt" else str(devroot)
    return hashlib.sha256(f"{transport_id}\0{identity}".encode("utf-8")).hexdigest()


def _descriptor(target_id: str, models: list[dict[str, Any]], devroot: Path) -> dict[str, Any]:
    transport_id, descriptor_id, label = _LOCAL_TARGETS[target_id]
    usable = [model for model in models if model.get("compatibility") == "chat" and model.get("availability", {}).get("state") == "available"]
    in_process = target_id == "transformers"
    available = in_process and bool(usable)
    return {
        "id": descriptor_id,
        "label": label,
        "protocol": descriptor_id,
        "transport_id": transport_id,
        "availability": _availability(
            "available" if available else "unavailable",
            "PROVIDER_LOCAL_CATALOG_READY" if available else "DENIED_LOCAL_RUNTIME_NOT_RUNNING",
            "The in-process Transformers catalog is ready." if available else "Model assets are recorded; start or repair a compatible runtime before sending.",
        ),
        "models": models,
        "default_model": None,
        "auth_modes": ["none"],
        "permission_modes": ["plan", "ask", "agent", "full"],
        "drivable": available,
        "managed": True,
        "provenance": {
            "transport_id": transport_id,
            "managed": True,
            "catalog_root_hash": _catalog_hash(devroot, transport_id),
        },
    }


def discover_target_descriptors(devroot: Path | None = None, checked_at: str | None = None) -> dict[str, dict[str, Any]]:
    """Return local target descriptors from filesystem and installed-module facts only."""

    root = resolve_devroot() if devroot is None else _physical_dir(devroot)
    stamped = checked_at or now()
    return {
        "ollama": _descriptor("ollama", _ollama_models(root, stamped), root),
        "llama-cpp": _descriptor("llama_cpp", _gguf_models(root, stamped), root),
        "transformers": _descriptor("transformers", _hf_models(root, stamped), root),
    }


def model_is_available(model: Mapping[str, Any]) -> bool:
    return model.get("compatibility") == "chat" and isinstance(model.get("availability"), Mapping) \
        and model["availability"].get("state") == "available"


def primary_model_location(model: Mapping[str, Any]) -> str | None:
    locations = model.get("locations")
    return locations[0] if isinstance(locations, list) and locations and isinstance(locations[0], str) else None


def merge_runtime_descriptor(catalog: Mapping[str, Any], live: Mapping[str, Any]) -> dict[str, Any]:
    """Combine exact filesystem metadata with a live endpoint catalog; neither source substitutes for the other."""

    merged = dict(live)
    live_models = {
        model.get("id"): dict(model) for model in live.get("models", [])
        if isinstance(model, Mapping) and isinstance(model.get("id"), str)
    }
    models: list[dict[str, Any]] = []
    for stored in catalog.get("models", []):
        if not isinstance(stored, Mapping):
            continue
        model = dict(stored)
        if model_is_available(model) and model.get("id") not in live_models:
            model["availability"] = _availability(
                "unavailable", "DENIED_MODEL_RUNTIME_NOT_ADVERTISED",
                "The asset is present but the selected runtime did not advertise this model.",
            )
        models.append(model)
        live_models.pop(model.get("id"), None)
    for model_id, live_model in live_models.items():
        models.append({
            **live_model,
            "availability": _availability(
                "unavailable", "DENIED_MODEL_LOCATION_UNKNOWN",
                "The runtime advertised this model but no validated local location was discovered.",
            ),
            "compatibility": "unknown", "locations": [], "runtime_ids": [],
        })
    models.sort(key=lambda model: str(model.get("id", "")).casefold())
    merged["models"] = models
    merged["drivable"] = bool(
        isinstance(live.get("availability"), Mapping)
        and live["availability"].get("state") == "available"
        and any(model_is_available(model) for model in models)
    )
    if not merged["drivable"] and isinstance(merged.get("availability"), Mapping) \
            and merged["availability"].get("state") == "available":
        merged["availability"] = _availability(
            "unavailable", "DENIED_PROVIDER_MODEL_CATALOG_UNAVAILABLE",
            "No model is both present at a validated location and advertised by this runtime.",
        )
    return merged


def _missing(previous: Mapping[str, Any], checked_at: str) -> dict[str, Any]:
    retained = dict(previous)
    retained["checked_at"] = checked_at
    retained["availability"] = _availability("unavailable", "DENIED_MODEL_ASSET_MISSING", "The last recorded model location is missing or invalid.")
    return retained


def _revalidate_previous(previous: Mapping[str, Any], checked_at: str) -> dict[str, Any]:
    """Recheck one retained model at its explicit persisted location."""

    model_id = previous.get("id")
    location = primary_model_location(previous)
    storage_kind = previous.get("storage_kind")
    if not isinstance(model_id, str) or not model_id or not location:
        raise CatalogError("persisted model identity or location is missing")
    path = Path(location)
    if storage_kind == "ollama_manifest":
        physical = _physical_file(path)
        model_root = next((parent.parent for parent in physical.parents if parent.name.casefold() == "manifests"), None)
        if model_root is None:
            raise CatalogError("persisted Ollama manifest is outside a models/manifests tree")
        return _ollama_model(model_root, physical, model_id, checked_at)
    if storage_kind == "gguf":
        physical = _physical_file(path)
        if physical.suffix.casefold() != ".gguf" or physical.name != model_id or physical.stat().st_size <= 0:
            raise CatalogError("persisted GGUF does not match the model id")
        return _model(
            model_id, "gguf", ["llama_cpp"], [physical], checked_at,
            _availability("available", "MODEL_ASSET_AVAILABLE", "The persisted GGUF file is present."),
            source_ref=previous.get("source_ref") if isinstance(previous.get("source_ref"), str) else None,
        )
    if storage_kind == "huggingface_snapshot":
        return _hf_snapshot_model(_physical_dir(path), model_id, checked_at)
    raise CatalogError("persisted model storage kind is unsupported")


def _merge_previous(current: dict[str, dict[str, Any]], previous: Mapping[str, Mapping[str, Any]], checked_at: str) -> None:
    for transport_id, descriptor in current.items():
        prior = previous.get(transport_id)
        prior_models = prior.get("models") if isinstance(prior, Mapping) else None
        if not isinstance(prior_models, list):
            continue
        by_id = {model["id"]: model for model in descriptor["models"] if isinstance(model, Mapping) and isinstance(model.get("id"), str)}
        for model in prior_models:
            if isinstance(model, Mapping) and isinstance(model.get("id"), str) and model["id"] not in by_id:
                try:
                    descriptor["models"].append(_revalidate_previous(model, checked_at))
                except (CatalogError, OSError, ValueError, json.JSONDecodeError):
                    descriptor["models"].append(_missing(model, checked_at))
        descriptor["models"].sort(key=lambda model: str(model.get("id", "")).casefold())


def retain_previous_models(
    current: Mapping[str, Any], previous: Mapping[str, Any] | None, checked_at: str | None = None,
) -> dict[str, Any]:
    """Retain disappeared persisted rows as unavailable in one freshly scanned target."""

    descriptor = dict(current)
    descriptor["models"] = [dict(model) for model in current.get("models", []) if isinstance(model, Mapping)]
    if not isinstance(previous, Mapping):
        return descriptor
    key = str(current.get("transport_id") or current.get("id") or "local")
    _merge_previous({key: descriptor}, {key: previous}, checked_at or now())
    return descriptor


def _validate_relink(target_id: str, model_id: str, raw_path: str, checked_at: str) -> dict[str, Any]:
    path = Path(raw_path)
    if not path.is_absolute():
        raise CatalogError("relink path must be absolute")
    if target_id == "ollama":
        model = _revalidate_previous({
            "id": model_id, "storage_kind": "ollama_manifest", "locations": [str(path)],
        }, checked_at)
        matches = [model]
    elif target_id == "llama_cpp":
        physical = _physical_file(path)
        if physical.suffix.casefold() != ".gguf" or physical.name != model_id or physical.stat().st_size <= 0:
            raise CatalogError("selected GGUF does not match the persisted model id")
        matches = [_model(model_id, "gguf", ["llama_cpp"], [physical], checked_at, _availability("available", "MODEL_ASSET_AVAILABLE", "The relinked GGUF file is present."))]
    else:
        snapshot = _physical_dir(path)
        matches = [_hf_snapshot_model(snapshot, model_id, checked_at)]
    invalid_asset = matches[0].get("availability", {}).get("code") == "DENIED_MODEL_ASSET_INVALID"
    if len(matches) != 1 or invalid_asset:
        raise CatalogError("selected location does not validate as the same model")
    return matches[0]


def reconcile_catalog(args: Mapping[str, Any]) -> dict[str, Any]:
    """C11 check, relink, or delete one model inside the fixed provider-target snapshot row."""

    workspace_root = args.get("workspace_root")
    action = args.get("action") or "check"
    target_id = args.get("target_id")
    model_id = args.get("model_id")
    raw_path = args.get("path")
    if not isinstance(workspace_root, str) or not workspace_root or not Path(workspace_root).is_absolute():
        return {"status": "DENIED", "code": "DENIED_CAPABILITY_WORKSPACE_ROOT", "required_action": "provide one absolute --workspace-root"}
    if action not in {"check", "relink", "delete"}:
        return {"status": "DENIED", "code": "DENIED_MODEL_CATALOG_ACTION", "required_action": "use --action check|relink|delete"}
    if action != "check" and (target_id not in _LOCAL_TARGETS or not isinstance(model_id, str) or not model_id):
        return {"status": "DENIED", "code": "DENIED_MODEL_CATALOG_TARGET", "required_action": "provide one local --target-id and exact --model-id"}
    try:
        persisted = capability_snapshots.read_snapshots(workspace_root)
        target_entry = persisted.get(capability_snapshots.PROVIDER_TARGET_SNAPSHOT_ID)
        envelope = target_entry.get("snapshot") if isinstance(target_entry, Mapping) else None
        previous = capability_snapshots.parse_provider_target_snapshot(envelope) or {}
        checked_at = now()
        local = discover_target_descriptors(checked_at=checked_at)
        _merge_previous(local, previous, checked_at)
        if action in {"relink", "delete"}:
            transport_id = _LOCAL_TARGETS[str(target_id)][0]
            models = local[transport_id]["models"]
            models[:] = [model for model in models if model.get("id") != model_id]
            if action == "relink":
                if not isinstance(raw_path, str) or not raw_path:
                    raise CatalogError("relink requires --path")
                models.append(_validate_relink(str(target_id), str(model_id), raw_path, checked_at))
                models.sort(key=lambda model: str(model.get("id", "")).casefold())
        merged = {transport: dict(descriptor) for transport, descriptor in previous.items() if transport not in local}
        merged.update(local)
        snapshot = capability_snapshots.provider_target_snapshot(merged)
        if snapshot is None:
            raise CatalogError("reconciled provider-target envelope is invalid")
        capability_snapshots.upsert_provider_target_snapshot(workspace_root, snapshot, probed_at=checked_at)
        return {
            "status": "OK", "action": action, "workspace_root": workspace_root, "checked_at": checked_at,
            "models": {transport: len(descriptor.get("models", [])) for transport, descriptor in local.items()},
            **({"target_id": target_id, "model_id": model_id} if action != "check" else {}),
        }
    except (CatalogError, OSError, RuntimeError, ValueError, json.JSONDecodeError) as error:
        return {
            "status": "DENIED", "code": "DENIED_MODEL_CATALOG_RECONCILE", "message": str(error)[:512],
            "required_action": "run K1 integrity, verify the selected physical model location, and retry",
        }


__all__ = [
    "discover_target_descriptors", "merge_runtime_descriptor", "model_is_available", "primary_model_location",
    "reconcile_catalog", "resolve_devroot", "retain_previous_models",
]
