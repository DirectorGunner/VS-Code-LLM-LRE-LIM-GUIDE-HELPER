"""Model catalog reconciliation: retained models rechecked at their recorded locations, relinks and the reconcile command.

The discovery, the file checks and the model records live in model_catalog.py and are reached through that module, so
a test may replace them there.
"""

from __future__ import annotations

from kaizen_components.language_text import word
from kaizen_components import message_display as display
from kaizen_components.payload_display import owned_payload

import json
from pathlib import Path
from typing import Any, Mapping

from . import capability_snapshots
from . import model_catalog as catalog
from .db import now


def _missing(previous: Mapping[str, Any], checked_at: str) -> dict[str, Any]:
    retained = dict(previous)
    retained["checked_at"] = checked_at
    retained["availability"] = catalog._availability("unavailable", "DENIED_MODEL_ASSET_MISSING", "The last recorded model location is missing or invalid.")
    return retained


def _revalidate_previous(previous: Mapping[str, Any], checked_at: str) -> dict[str, Any]:
    """Recheck one retained model at its explicit persisted location."""

    model_id = previous.get("id")
    location = catalog.primary_model_location(previous)
    storage_kind = previous.get("storage_kind")
    if not isinstance(model_id, str) or not model_id or not location:
        raise catalog.CatalogError("persisted model identity or location is missing")
    path = Path(location)
    if storage_kind == "ollama_manifest":
        physical = catalog._physical_file(path)
        model_root = next((parent.parent for parent in physical.parents if parent.name.casefold() == "manifests"), None)
        if model_root is None:
            raise display.exception(catalog.CatalogError, 'core.manage.catalog.error.manifest_tree')
        return catalog._ollama_model(model_root, physical, model_id, checked_at)
    if storage_kind == "gguf":
        physical = catalog._physical_file(path)
        if physical.suffix.casefold() != ".gguf" or physical.name != model_id or physical.stat().st_size <= 0:
            raise catalog.CatalogError("persisted GGUF does not match the model id")
        return catalog._model(
            model_id, "gguf", ["llama_cpp"], [physical], checked_at,
            catalog._availability("available", "MODEL_ASSET_AVAILABLE", "The persisted GGUF file is present."),
            source_ref=previous.get("source_ref") if isinstance(previous.get("source_ref"), str) else None,
        )
    if storage_kind == "huggingface_snapshot":
        return catalog._hf_snapshot_model(catalog._physical_dir(path), model_id, checked_at)
    raise catalog.CatalogError("persisted model storage kind is unsupported")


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
                except (catalog.CatalogError, OSError, ValueError, json.JSONDecodeError):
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
        raise display.exception(catalog.CatalogError, 'core.manage.catalog.error.relink_absolute')
    if target_id == "ollama":
        model = _revalidate_previous({
            "id": model_id, "storage_kind": "ollama_manifest", "locations": [str(path)],
        }, checked_at)
        matches = [model]
    elif target_id == "llama_cpp":
        physical = catalog._physical_file(path)
        if physical.suffix.casefold() != ".gguf" or physical.name != model_id or physical.stat().st_size <= 0:
            raise display.exception(catalog.CatalogError, 'core.manage.catalog.error.gguf_identity')
        matches = [catalog._model(model_id, "gguf", ["llama_cpp"], [physical], checked_at, catalog._availability("available", "MODEL_ASSET_AVAILABLE", "The relinked GGUF file is present."))]
    else:
        snapshot = catalog._physical_dir(path)
        matches = [catalog._hf_snapshot_model(snapshot, model_id, checked_at)]
    invalid_asset = matches[0].get("availability", {}).get("code") == "DENIED_MODEL_ASSET_INVALID"
    if len(matches) != 1 or invalid_asset:
        raise display.exception(catalog.CatalogError, 'core.manage.catalog.error.location_identity')
    return matches[0]


def reconcile_catalog(args: Mapping[str, Any]) -> dict[str, Any]:
    """Check, relink, or delete one model inside the fixed provider-target snapshot row."""

    workspace_root = args.get("workspace_root")
    action = args.get("action") or "check"
    target_id = args.get("target_id")
    model_id = args.get("model_id")
    raw_path = args.get("path")
    if not isinstance(workspace_root, str) or not workspace_root or not Path(workspace_root).is_absolute():
        remedy = display.text('core.manage.catalog.action.workspace', workspace_field=display.capture(display.text('field.workspace_root')), input_flag=display.capture(display.text('flag.input_json')))
        return owned_payload({'status': 'DENIED', 'code': 'DENIED_CAPABILITY_WORKSPACE_ROOT', 'required_action': word('runtime.core.required_action.name_absolute_workspace_root')}, required_action=remedy)
    if action not in {"check", "relink", "delete"}:
        remedy = display.text('core.manage.catalog.action.action', action_field=display.capture(display.text('field.action')), check=display.capture(display.text('choice.model_action.check')), relink=display.capture(display.text('choice.model_action.relink')), delete=display.capture(display.text('choice.model_action.delete')), input_flag=display.capture(display.text('flag.input_json')))
        return owned_payload({'status': 'DENIED', 'code': 'DENIED_MODEL_CATALOG_ACTION', 'required_action': word('runtime.core.required_action.name_action_check_relink')}, required_action=remedy)
    if action != "check" and (target_id not in catalog._LOCAL_TARGETS or not isinstance(model_id, str) or not model_id):
        remedy = display.text('core.manage.catalog.action.target', target_field=display.capture(display.text('field.target_id')), model_field=display.capture(display.text('field.model_id')), input_flag=display.capture(display.text('flag.input_json')))
        return owned_payload({'status': 'DENIED', 'code': 'DENIED_MODEL_CATALOG_TARGET', 'required_action': word('runtime.core.required_action.name_local_target_id')}, required_action=remedy)
    try:
        persisted = capability_snapshots.read_snapshots(workspace_root)
        target_entry = persisted.get(capability_snapshots.PROVIDER_TARGET_SNAPSHOT_ID)
        envelope = target_entry.get("snapshot") if isinstance(target_entry, Mapping) else None
        previous = capability_snapshots.parse_provider_target_snapshot(envelope) or {}
        checked_at = now()
        local = catalog.discover_target_descriptors(checked_at=checked_at)
        _merge_previous(local, previous, checked_at)
        if action in {"relink", "delete"}:
            transport_id = catalog._LOCAL_TARGETS[str(target_id)][0]
            models = local[transport_id]["models"]
            models[:] = [model for model in models if model.get("id") != model_id]
            if action == "relink":
                if not isinstance(raw_path, str) or not raw_path:
                    message = display.text('core.manage.catalog.error.relink_payload', path_field=display.capture(display.text('field.path')),
                        input_flag=display.capture(display.text('flag.input_json')))
                    raise display.attach(catalog.CatalogError('relink requires --path'),
                        display.Message(message.key, message.captures, 'relink requires --path'))
                models.append(_validate_relink(str(target_id), str(model_id), raw_path, checked_at))
                models.sort(key=lambda model: str(model.get("id", "")).casefold())
        merged = {transport: dict(descriptor) for transport, descriptor in previous.items() if transport not in local}
        merged.update(local)
        snapshot = capability_snapshots.provider_target_snapshot(merged)
        if snapshot is None:
            raise display.exception(catalog.CatalogError, 'core.manage.catalog.error.invalid_envelope')
        capability_snapshots.upsert_provider_target_snapshot(workspace_root, snapshot, probed_at=checked_at)
        return {
            "status": "OK", "action": action, "workspace_root": workspace_root, "checked_at": checked_at,
            "models": {transport: len(descriptor.get("models", [])) for transport, descriptor in local.items()},
            **({"target_id": target_id, "model_id": model_id} if action != "check" else {}),
        }
    except (catalog.CatalogError, OSError, RuntimeError, ValueError, json.JSONDecodeError) as error:
        message = display.text('core.manage.catalog.error.bounded', error=display.capture(error, conversion='s'))
        remedy = display.text('core.manage.catalog.action.retry', family=display.capture(display.text('family.verify')), area=display.capture(display.text('area.database')), verb=display.capture(display.text('verb.check')))
        return owned_payload({'status': 'DENIED', 'code': 'DENIED_MODEL_CATALOG_RECONCILE', 'message': message.canonical,
            'required_action': word('runtime.core.required_action.run_verify_database_check_integrity')}, message=message, required_action=remedy)
