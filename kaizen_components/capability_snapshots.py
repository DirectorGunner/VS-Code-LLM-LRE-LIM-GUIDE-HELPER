"""ARC-039 durable capability snapshot store (daemon-internal, not a CLI record op).

Capability discovery is expensive (a Claude worker probe alone can spend ~135s on SDK init plus six 5s
feature probes). Re-running it on every ``Discover providers`` click blocks the composer and mints a
phantom ``ar_*`` run. This module persists each engine's exact capability wire object to the
``capability_snapshots`` table so ``session/capabilities`` without refresh serves the last-good snapshot
INSTANTLY (ARC-039), while background revalidation diffs against the persisted rows (ARC-040).

One row per ``(workspace_root, engine_id)``; the reserved ``provider_targets`` key stores one validated
public exact-target envelope without adding another table:
- ``snapshot_json``          -- the exact public engine wire object or validated target envelope.
- ``endpoint_config_hash``   -- the endpoint identity the probe observed (lets a full probe short-circuit
                                its forced catalog refresh when the endpoint is unchanged).
- ``probed_at``              -- the UTC instant the probe completed (surfaces staleness in the wire shape).

Writes are per-engine (``upsert_snapshot``) so one slow engine never blocks persisting the others. This
is a rebuildable derived cache, not history: an upsert REPLACES the row. The retained legacy
``is_test`` marker is read-excluded and rejects new test writes.
"""

from __future__ import annotations

import json
import re
from typing import Any, Mapping

from .db import now, read_retry, write_tx
from .db_schema import MIGRATION_ID, SCHEMA_VERSION
from .hashing import utc_text_hash

# A Windows drive-letter root (``D:\...`` or ``d:/...``). VS Code hands the workspace root over with either
# drive-letter casing depending on how the window was opened, so a case-sensitive ``workspace_root`` key match
# silently misses rows written under the other casing (gotcha g_20260722035221_985f161e34). The stored key is
# casefolded on win32-style roots so a ``d:\`` activation still finds a ``D:\``-probed snapshot; POSIX roots
# (case-sensitive filesystems) are left byte-exact.
_WIN32_DRIVE_ROOT = re.compile(r"^[A-Za-z]:[\\/]")
PROVIDER_TARGET_SNAPSHOT_ID = "provider_targets"
PROVIDER_TARGET_SNAPSHOT_TYPE = "provider-target-catalog-v1"
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_TARGET_IDENTITIES = (
    ("codex_extension", "codex-vscode", "codex", "command"),
    ("claude_code_extension", "claude-vscode", "claude", "command"),
    ("codex_cli", "codex-cli", "codex", "command"),
    ("claude_cli", "claude-cli", "claude", "command"),
    ("ollama", "ollama", "ollama", "managed"),
    ("llama_cpp", "llama-cpp", "openai_compatible", "managed"),
    ("transformers", "transformers", "transformers", "managed"),
)
_TARGET_SNAPSHOT_MAX_BYTES = 2 * 1024 * 1024
_TARGET_MAX_MODELS = 256
_TARGET_MAX_LIST_ITEMS = 64
_TARGET_MAX_ID_BYTES = 256
_TARGET_MAX_LABEL_BYTES = 256
_TARGET_MAX_TEXT_BYTES = 256
_TARGET_AUTH_MODES = frozenset({"none", "subscription", "api-key"})
_TARGET_PERMISSION_MODES = frozenset({"plan", "ask", "agent", "full"})
_TARGET_AVAILABILITY_STATES = frozenset({"available", "degraded", "unavailable"})
_TARGET_MACHINE_CODE = re.compile(r"^[A-Z][A-Z0-9_]{0,127}$")
_TARGET_STORAGE_KINDS = frozenset({"ollama_manifest", "gguf", "huggingface_snapshot"})
_TARGET_MODEL_COMPATIBILITY = frozenset({"chat", "non_chat", "unknown"})
_TARGET_MODEL_RUNTIME_IDS = frozenset({"ollama", "llama_cpp", "transformers", "vllm"})


def normalize_workspace_root(workspace_root: str) -> str:
    """Return the casing-normalized ``workspace_root`` match key (ARC-039).

    Casefolds a Windows drive-letter root so ``d:\\repo`` and ``D:\\repo`` collapse to one key; a POSIX root
    (case-sensitive) is returned unchanged. This is the KEY only -- the caller keeps the original text for
    display. Idempotent, so re-normalizing a stored key is a no-op.
    """

    return workspace_root.casefold() if _WIN32_DRIVE_ROOT.match(workspace_root) else workspace_root


def _bounded_text(value: Any, max_bytes: int = _TARGET_MAX_TEXT_BYTES) -> str | None:
    if not isinstance(value, str) or not value or "\x00" in value:
        return None
    try:
        if len(value.encode("utf-8")) > max_bytes:
            return None
    except UnicodeEncodeError:
        return None
    return value


def _bounded_label(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    return _bounded_text(value.strip(), _TARGET_MAX_LABEL_BYTES)


def _bounded_string_list(
    value: Any,
    allowed: frozenset[str] | None = None,
    *,
    max_items: int = _TARGET_MAX_LIST_ITEMS,
    max_bytes: int = _TARGET_MAX_TEXT_BYTES,
) -> list[str] | None:
    if not isinstance(value, list) or len(value) > max_items:
        return None
    clean: list[str] = []
    for item in value:
        text = _bounded_text(item, max_bytes)
        if text is not None and (allowed is None or text in allowed) and text not in clean:
            clean.append(text)
    return clean


def _target_model(value: Any, transport_id: str) -> dict[str, Any] | None:
    if not isinstance(value, Mapping):
        return None
    model_id = _bounded_text(value.get("id"), _TARGET_MAX_ID_BYTES)
    if model_id is None:
        return None
    label = _bounded_label(value.get("label"))
    if label is None:
        return None
    clean: dict[str, Any] = {"id": model_id, "label": label}
    efforts = _bounded_string_list(value.get("reasoning_efforts"))
    if efforts is not None:
        clean["reasoning_efforts"] = efforts
    if "default_effort" in value:
        default_effort = _bounded_text(value.get("default_effort"))
        clean["default_effort"] = (
            default_effort if default_effort is not None and default_effort in (efforts or []) else None
        )
    if isinstance(value.get("is_default"), bool):
        clean["is_default"] = value["is_default"]
    if value.get("selector_kind") == "provider_alias":
        clean["selector_kind"] = "provider_alias"
    if value.get("transport_id") == transport_id:
        clean["transport_id"] = transport_id
    description = _bounded_text(value.get("description"), 1024)
    if description is not None:
        clean["description"] = description
    storage_kind = _bounded_text(value.get("storage_kind"))
    if storage_kind in _TARGET_STORAGE_KINDS:
        clean["storage_kind"] = storage_kind
    runtime_ids = _bounded_string_list(value.get("runtime_ids"), _TARGET_MODEL_RUNTIME_IDS)
    if runtime_ids is not None:
        clean["runtime_ids"] = runtime_ids
    locations = _bounded_string_list(value.get("locations"), max_items=32, max_bytes=4096)
    if locations is not None:
        clean["locations"] = locations
    source_ref = _bounded_text(value.get("source_ref"), 1024)
    if source_ref is not None:
        clean["source_ref"] = source_ref
    checked_at = _bounded_text(value.get("checked_at"), 64)
    if checked_at is not None:
        clean["checked_at"] = checked_at
    compatibility = _bounded_text(value.get("compatibility"))
    if compatibility in _TARGET_MODEL_COMPATIBILITY:
        clean["compatibility"] = compatibility
    availability = value.get("availability")
    if isinstance(availability, Mapping):
        state = _bounded_text(availability.get("state"))
        code = _bounded_text(availability.get("code"), 128)
        if state in {"available", "unavailable"} and code is not None \
                and _TARGET_MACHINE_CODE.fullmatch(code) is not None:
            clean_availability = {"state": state, "code": code}
            message = _bounded_text(availability.get("message"), 512)
            if message is not None:
                clean_availability["message"] = message
            clean["availability"] = clean_availability
    return clean


def _target_entry(
    target_id: str,
    transport_id: str,
    descriptor_id: str,
    provenance_kind: str,
    value: Any,
) -> dict[str, Any] | None:
    if not isinstance(value, Mapping) or value.get("id") != descriptor_id \
            or value.get("transport_id") != transport_id:
        return None
    provenance = value.get("provenance")
    if not isinstance(provenance, Mapping) or provenance.get("transport_id") != transport_id:
        return None
    if provenance_kind == "command":
        identity = provenance.get("command_sha256")
        if not isinstance(identity, str) or _SHA256.fullmatch(identity) is None:
            return None
        public_provenance = {
            "transport_id": transport_id,
            "command_sha256": identity,
        }
    else:
        endpoint_identity = provenance.get("endpoint_config_hash")
        catalog_identity = provenance.get("catalog_root_hash")
        identity_key = (
            "endpoint_config_hash" if isinstance(endpoint_identity, str) and _SHA256.fullmatch(endpoint_identity)
            else "catalog_root_hash" if isinstance(catalog_identity, str) and _SHA256.fullmatch(catalog_identity)
            else None
        )
        if provenance.get("managed") is not True or identity_key is None:
            return None
        public_provenance = {
            "transport_id": transport_id,
            "managed": True,
            identity_key: provenance[identity_key],
        }
    descriptor: dict[str, Any] = {
        "id": descriptor_id,
        "transport_id": transport_id,
    }
    label = _bounded_label(value.get("label"))
    if label is not None:
        descriptor["label"] = label
    protocol = _bounded_text(value.get("protocol"))
    if protocol is not None:
        descriptor["protocol"] = protocol
    availability = value.get("availability")
    if not isinstance(availability, Mapping):
        return None
    state = _bounded_text(availability.get("state"))
    if state not in _TARGET_AVAILABILITY_STATES:
        return None
    public_availability = {"state": state}
    code = _bounded_text(availability.get("code"), 128)
    if code is not None and _TARGET_MACHINE_CODE.fullmatch(code) is not None:
        public_availability["code"] = code
    descriptor["availability"] = public_availability
    raw_models = value.get("models", [])
    if not isinstance(raw_models, list) or len(raw_models) > _TARGET_MAX_MODELS:
        return None
    clean_models: list[dict[str, Any]] = []
    model_ids: set[str] = set()
    for model in raw_models:
        clean = _target_model(model, transport_id)
        if clean is None or clean["id"] in model_ids:
            return None
        model_id = clean["id"]
        model_ids.add(model_id)
        clean_models.append(clean)
    descriptor["models"] = clean_models
    if "default_model" in value:
        default_model = _bounded_text(value.get("default_model"), _TARGET_MAX_ID_BYTES)
        descriptor["default_model"] = default_model if default_model in model_ids else None
    default_reasoning_effort = _bounded_text(value.get("default_reasoning_effort"))
    default_model_id = descriptor.get("default_model")
    default_model = next(
        (model for model in clean_models if model["id"] == default_model_id),
        None,
    )
    if default_reasoning_effort is not None and isinstance(default_model, Mapping) \
            and default_reasoning_effort in default_model.get("reasoning_efforts", []):
        descriptor["default_reasoning_effort"] = default_reasoning_effort
    attested_efforts = _bounded_string_list(value.get("attested_effort_levels"))
    if attested_efforts is not None:
        descriptor["attested_effort_levels"] = attested_efforts
    auth_modes = _bounded_string_list(value.get("auth_modes"), _TARGET_AUTH_MODES)
    if auth_modes is not None:
        descriptor["auth_modes"] = auth_modes
    permission_modes = _bounded_string_list(value.get("permission_modes"), _TARGET_PERMISSION_MODES)
    if permission_modes is not None:
        descriptor["permission_modes"] = permission_modes
    if isinstance(value.get("drivable"), bool):
        descriptor["drivable"] = value["drivable"]
    usable_models = [
        model for model in clean_models
        if not isinstance(model.get("availability"), Mapping)
        or (
            model["availability"].get("state") == "available"
            and model.get("compatibility", "chat") == "chat"
        )
    ]
    if descriptor.get("drivable") is True and (state != "available" or not usable_models):
        return None
    if provenance_kind == "managed":
        if value.get("managed") is not True:
            return None
        descriptor["managed"] = True
    try:
        canonical = json.loads(json.dumps(
            {
                "id": target_id,
                "transport_id": transport_id,
                "descriptor": descriptor,
                "provenance": public_provenance,
            },
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ))
    except (TypeError, ValueError):
        return None
    return canonical


def provider_target_snapshot(descriptors: Mapping[str, Any]) -> dict[str, Any] | None:
    """Return one bounded public exact-target envelope keyed by canonical transport identity."""

    targets: list[dict[str, Any]] = []
    for target_id, transport_id, descriptor_id, provenance_kind in _TARGET_IDENTITIES:
        value = descriptors.get(transport_id)
        if value is None:
            continue
        entry = _target_entry(
            target_id,
            transport_id,
            descriptor_id,
            provenance_kind,
            value,
        )
        if entry is None:
            return None
        targets.append(entry)
    envelope = {"type": PROVIDER_TARGET_SNAPSHOT_TYPE, "targets": targets}
    if not targets or len(json.dumps(envelope, ensure_ascii=False).encode("utf-8")) > _TARGET_SNAPSHOT_MAX_BYTES:
        return None
    return envelope


def parse_provider_target_snapshot(value: Any) -> dict[str, dict[str, Any]] | None:
    """Validate one persisted target envelope; malformed values stay isolated from engine snapshots."""

    try:
        encoded_size = len(json.dumps(value, ensure_ascii=False).encode("utf-8"))
    except (TypeError, ValueError):
        return None
    if encoded_size > _TARGET_SNAPSHOT_MAX_BYTES:
        return None
    if not isinstance(value, Mapping) or set(value) != {"type", "targets"} \
            or value.get("type") != PROVIDER_TARGET_SNAPSHOT_TYPE \
            or not isinstance(value.get("targets"), list) or not value["targets"] \
            or len(value["targets"]) > len(_TARGET_IDENTITIES):
        return None
    raw_by_id = {
        item.get("id"): item
        for item in value["targets"]
        if isinstance(item, Mapping) and isinstance(item.get("id"), str)
    }
    if len(raw_by_id) != len(value["targets"]):
        return None
    descriptors: dict[str, dict[str, Any]] = {}
    for target_id, transport_id, descriptor_id, provenance_kind in _TARGET_IDENTITIES:
        raw = raw_by_id.get(target_id)
        if raw is None:
            continue
        if set(raw) != {"id", "transport_id", "descriptor", "provenance"} \
                or raw.get("transport_id") != transport_id \
                or not isinstance(raw.get("descriptor"), Mapping) \
                or not isinstance(raw.get("provenance"), Mapping):
            return None
        rebuilt = {
            **dict(raw["descriptor"]),
            "transport_id": transport_id,
            "provenance": dict(raw["provenance"]),
        }
        entry = _target_entry(
            target_id,
            transport_id,
            descriptor_id,
            provenance_kind,
            rebuilt,
        )
        if entry is None or entry != raw:
            return None
        descriptors[transport_id] = rebuilt
    if set(raw_by_id) != {
        target_id for target_id, *_rest in _TARGET_IDENTITIES
        if target_id in raw_by_id
    }:
        return None
    canonical = provider_target_snapshot(descriptors)
    if canonical is None or canonical != value:
        return None
    return descriptors


def _upsert_snapshot(
    workspace_root: str,
    engine_id: str,
    snapshot: Mapping[str, Any],
    *,
    endpoint_config_hash: str | None = None,
    probed_at: str | None = None,
    test: bool = False,
) -> dict[str, Any]:
    if test:
        raise ValueError("legacy is_test writes are retired; use the retained tests table")
    stamped = probed_at or now()
    # Casing normalization (ARC-039): the stored key is casefolded on a win32 drive-letter root so a later
    # read under the other drive-letter casing still hits this row. The composite PK collapses to one row per
    # (normalized_root, engine), so a re-probe under either casing REPLACES rather than duplicates.
    stored_root = normalize_workspace_root(workspace_root)
    snapshot_json = json.dumps(snapshot, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    content_hash = utc_text_hash(
        {
            "workspace_root": stored_root,
            "engine_id": engine_id,
            "snapshot": snapshot_json,
            "endpoint_config_hash": endpoint_config_hash,
            "probed_at": stamped,
        }
    )
    def op(conn: Any, _attempt: int) -> None:
        cursor = conn.execute(
            "INSERT INTO capability_snapshots "
            "(workspace_root, engine_id, snapshot_json, endpoint_config_hash, probed_at, content_hash, is_test) "
            "VALUES (?, ?, ?, ?, ?, ?, 0) "
            "ON CONFLICT(workspace_root, engine_id) DO UPDATE SET "
            "snapshot_json=excluded.snapshot_json, "
            "endpoint_config_hash=excluded.endpoint_config_hash, "
            "probed_at=excluded.probed_at, content_hash=excluded.content_hash "
            "WHERE capability_snapshots.is_test = 0",
            (stored_root, engine_id, snapshot_json, endpoint_config_hash, stamped, content_hash),
        )
        if getattr(cursor, "rowcount", 1) != 1:
            raise ValueError("a retained legacy test snapshot occupies this identity")

    write_tx(op)
    return {"probed_at": stamped, "content_hash": content_hash}


def upsert_snapshot(
    workspace_root: str,
    engine_id: str,
    snapshot: Mapping[str, Any],
    *,
    endpoint_config_hash: str | None = None,
    probed_at: str | None = None,
    test: bool = False,
) -> dict[str, Any]:
    """Persist one non-reserved engine snapshot."""

    if engine_id == PROVIDER_TARGET_SNAPSHOT_ID:
        raise ValueError("reserved provider target snapshot requires its dedicated writer")
    return _upsert_snapshot(
        workspace_root,
        engine_id,
        snapshot,
        endpoint_config_hash=endpoint_config_hash,
        probed_at=probed_at,
        test=test,
    )


def upsert_provider_target_snapshot(
    workspace_root: str,
    snapshot: Mapping[str, Any],
    *,
    probed_at: str | None = None,
    test: bool = False,
) -> dict[str, Any]:
    """Persist one nonempty validated provider-target envelope."""

    if parse_provider_target_snapshot(snapshot) is None:
        raise ValueError("reserved provider target snapshot envelope is invalid or empty")
    return _upsert_snapshot(
        workspace_root,
        PROVIDER_TARGET_SNAPSHOT_ID,
        snapshot,
        probed_at=probed_at,
        test=test,
    )


def read_snapshots(workspace_root: str) -> dict[str, dict[str, Any]]:
    """Return ``{engine_id: {"snapshot", "endpoint_config_hash", "probed_at"}}`` for a workspace.

    Casing normalization (ARC-039): the query key is casefolded on a win32 drive-letter root so a ``d:\\``
    activation still finds a ``D:\\``-probed row. Rows written before this normalization landed carry an
    un-normalized (e.g. uppercase-drive) key; a one-time COLLATE NOCASE fallback matches them case-insensitively
    so today's stored uppercase rows keep hydrating the composer until the next probe re-persists them normalized.

    A malformed persisted ``snapshot_json`` raises: callers must not mistake a corrupt cache row for
    an empty or partial successful catalog."""

    normalized = normalize_workspace_root(workspace_root)

    def query(conn: Any, *, nocase: bool = False) -> list[tuple[Any, ...]]:
        identity = conn.execute(
            "SELECT schema_version, migration_id FROM schema_version WHERE id = 'current'"
        ).fetchone()
        if identity is None or identity[0] != SCHEMA_VERSION or identity[1] != MIGRATION_ID:
            raise RuntimeError("capability snapshot schema identity mismatch")
        sql = (
            "SELECT engine_id, snapshot_json, endpoint_config_hash, probed_at "
            "FROM capability_snapshots WHERE workspace_root = ? COLLATE NOCASE AND is_test = 0"
            if nocase else
            "SELECT engine_id, snapshot_json, endpoint_config_hash, probed_at "
            "FROM capability_snapshots WHERE workspace_root = ? AND is_test = 0"
        )
        return list(conn.execute(sql, (normalized,)).fetchall())

    rows = read_retry(
        lambda conn: query(conn)
    )
    if not rows and _WIN32_DRIVE_ROOT.match(workspace_root):
        # A win32 root whose stored rows predate normalization (their key is not casefolded, e.g. an
        # uppercase-drive ``D:\`` key). Match the normalized key case-insensitively so those legacy rows
        # still resolve regardless of which drive-letter casing this activation opened under.
        rows = read_retry(
            lambda conn: query(conn, nocase=True)
        )
    result: dict[str, dict[str, Any]] = {}
    for engine_id, snapshot_json, endpoint_config_hash, probed_at in rows:
        try:
            snapshot = json.loads(snapshot_json)
        except (TypeError, ValueError) as error:
            raise ValueError(f"persisted capability snapshot JSON is invalid for engine {engine_id}") from error
        if not isinstance(snapshot, Mapping):
            raise ValueError(f"persisted capability snapshot JSON is not an object for engine {engine_id}")
        result[str(engine_id)] = {
            "snapshot": dict(snapshot),
            "endpoint_config_hash": endpoint_config_hash,
            "probed_at": probed_at,
        }
    return result
