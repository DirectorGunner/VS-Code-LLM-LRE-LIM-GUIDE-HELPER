"""Bounded top-level function fragments for kaizen_components.composer_profile_store."""

from __future__ import annotations

from typing import Any, Callable
from pathlib import Path

from kaizen_components.json_text import json_text
from kaizen_components.language_text import word
from ..paths import shown_path
from ..composer_profile_support import (
    AUTH_MODES,
    BUNDLE_FORMAT,
    CONFLICT_POLICIES,
    CryptoError,
    FORMAT_VERSION,
    KaizenDenied,
    MAX_BUNDLE_BYTES,
    MAX_PROFILE_COUNT,
    MAX_PROFILE_NAME_CODEPOINTS,
    MAX_REQUEST_BYTES,
    STATE_CIPHERTEXT_SETTING,
    STATE_FORMAT,
    STATE_KEY_SETTING,
    SecretBox,
    _INVISIBLE,
    _absolute_path,
    _atomic_write,
    _b64decode,
    _b64encode,
    _canonical_bytes,
    _clean_id,
    _clean_ids,
    _decode_workspace_key,
    _passphrase,
    _timestamp,
    argparse,
    db,
    emit,
    emit_error,
    hashlib,
    json,
    pwhash,
    sys,
    unicodedata,
    utils,
)
def empty_state() -> dict[str, Any]:
    return {"version": 1, "mru": {"services": [], "modelsByService": {}}, "profiles": [], "selectedProfileByService": {}}
def sanitize_profile_name(value: object) -> str:
    """Mirror the extension-host sanitizer for persisted and imported display names."""
    if not isinstance(value, str):
        return ""
    visible = unicodedata.normalize("NFKC", value)
    visible = _INVISIBLE.sub("", visible)
    visible = " ".join(visible.split())
    return visible[:MAX_PROFILE_NAME_CODEPOINTS]
def normalize_state(value: object) -> dict[str, Any]:
    """Return the bounded version-1 state shape and discard every unrecognized field."""
    if not isinstance(value, dict):
        return empty_state()
    mru = value.get("mru")
    mru_source = mru if isinstance(mru, dict) else {}
    services = _clean_ids(mru_source.get("services"))
    models_by_service: dict[str, list[str]] = {}
    source_models = mru_source.get("modelsByService")
    if isinstance(source_models, dict):
        for raw_service, raw_models in list(source_models.items())[:MAX_PROFILE_COUNT]:
            service = _clean_id(raw_service)
            if service:
                models_by_service[service] = _clean_ids(raw_models)

    profiles: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    source_profiles = value.get("profiles")
    if isinstance(source_profiles, list):
        for candidate in source_profiles:
            if len(profiles) >= MAX_PROFILE_COUNT or not isinstance(candidate, dict):
                continue
            profile_id = _clean_id(candidate.get("id"))
            service = _clean_id(candidate.get("serviceValue"))
            name = sanitize_profile_name(candidate.get("name"))
            auth_mode = candidate.get("authMode")
            if not profile_id or profile_id in seen_ids or not service or not name or auth_mode not in AUTH_MODES:
                continue
            seen_ids.add(profile_id)
            profile: dict[str, Any] = {"id": profile_id, "serviceValue": service, "name": name, "authMode": auth_mode}
            for field in ("createdAt", "updatedAt", "lastUsedAt"):
                timestamp = _timestamp(candidate.get(field))
                if timestamp is not None:
                    profile[field] = timestamp
            profiles.append(profile)

    selected: dict[str, str] = {}
    source_selected = value.get("selectedProfileByService")
    if isinstance(source_selected, dict):
        for raw_service, raw_profile in list(source_selected.items())[:MAX_PROFILE_COUNT]:
            service = _clean_id(raw_service)
            profile_id = _clean_id(raw_profile)
            if service and profile_id and any(row["id"] == profile_id and row["serviceValue"] == service for row in profiles):
                selected[service] = profile_id
    return {
        "version": 1,
        "mru": {"services": services, "modelsByService": models_by_service},
        "profiles": profiles,
        "selectedProfileByService": selected,
    }
def load_workspace_state() -> dict[str, Any]:
    """Decrypt the current workspace state without creating a key on a read-only empty store."""
    rows = db.fetch_all(
        "SELECT key, value FROM db_settings WHERE key IN (?, ?)",
        (STATE_KEY_SETTING, STATE_CIPHERTEXT_SETTING),
    )
    settings = {str(key): str(value) for key, value in rows}
    encrypted = settings.get(STATE_CIPHERTEXT_SETTING)
    if encrypted is None:
        return empty_state()
    key = _decode_workspace_key(settings.get(STATE_KEY_SETTING))
    return _decrypt_at_rest(encrypted, key)
def save_workspace_state(value: object) -> dict[str, Any]:
    """Normalize and atomically re-encrypt state under the workspace key stored in Turso."""
    normalized = normalize_state(value)

    def replace(_current: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        return normalized, {"status": "OK", "action": "save", "state": normalized}

    return _mutate_workspace_state(replace)
def export_bundle(value: dict[str, Any]) -> dict[str, Any]:
    """Write a portable authenticated profile bundle; no workspace path or MRU state is exported."""
    from kaizen_components.composer_profile_persistence.conflicts_and_crypto import _validate_transfer_profiles

    destination = _absolute_path(value.get("destinationPath"), "DENIED_PROFILE_BUNDLE_DESTINATION")
    passphrase = _passphrase(value.get("passphrase"))
    allow_overwrite = value.get("allowOverwrite") is True
    state = load_workspace_state()
    profiles = _validate_transfer_profiles(state["profiles"])
    if not profiles:
        raise KaizenDenied(
            "DENIED_PROFILE_BUNDLE_EMPTY",
            {"required_action": word('runtime.core.required_action.create_least_named_profile')},
            exit_code=2,
        )
    salt = utils.random(pwhash.argon2id.SALTBYTES)
    transfer_key = pwhash.argon2id.kdf(
        SecretBox.KEY_SIZE,
        passphrase,
        salt,
        opslimit=pwhash.argon2id.OPSLIMIT_INTERACTIVE,
        memlimit=pwhash.argon2id.MEMLIMIT_INTERACTIVE,
    )
    plaintext = _canonical_bytes({"format": BUNDLE_FORMAT, "version": FORMAT_VERSION, "profiles": profiles})
    ciphertext = bytes(SecretBox(transfer_key).encrypt(plaintext))
    envelope = {
        "format": BUNDLE_FORMAT,
        "version": FORMAT_VERSION,
        "kdf": {
            "name": "argon2id",
            "salt": _b64encode(salt),
            "opslimit": pwhash.argon2id.OPSLIMIT_INTERACTIVE,
            "memlimit": pwhash.argon2id.MEMLIMIT_INTERACTIVE,
        },
        "cipher": {"name": "xsalsa20-poly1305", "box": _b64encode(ciphertext)},
    }
    encoded = (json_text(envelope, indent=2, sort_keys=True) + "\n").encode("utf-8")
    _atomic_write(destination, encoded, allow_overwrite=allow_overwrite)
    return {
        "status": "OK",
        "action": "export",
        "path": shown_path(destination),
        "profileCount": len(profiles),
        "sha256": hashlib.sha256(encoded).hexdigest(),
    }
def inspect_bundle(value: dict[str, Any]) -> dict[str, Any]:
    """Authenticate a transfer bundle and return only non-secret conflict metadata."""
    from kaizen_components.composer_profile_persistence.conflicts_and_crypto import _profile_conflicts

    source = _absolute_path(value.get("sourcePath"), "DENIED_PROFILE_BUNDLE_SOURCE")
    profiles = _decrypt_bundle(source, _passphrase(value.get("passphrase")))
    current = load_workspace_state()
    conflicts = _profile_conflicts(current["profiles"], profiles)
    return {
        "status": "OK",
        "action": "inspect-import",
        "profileCount": len(profiles),
        "profiles": profiles,
        "conflicts": conflicts,
    }
def import_bundle(value: dict[str, Any]) -> dict[str, Any]:
    """Authenticate, merge with an explicit policy, and re-encrypt under the destination workspace key."""
    source = _absolute_path(value.get("sourcePath"), "DENIED_PROFILE_BUNDLE_SOURCE")
    profiles = _decrypt_bundle(source, _passphrase(value.get("passphrase")))
    conflict_policy = value.get("conflictPolicy")
    if conflict_policy not in CONFLICT_POLICIES:
        raise KaizenDenied(
            "DENIED_PROFILE_BUNDLE_CONFLICT_POLICY",
            {"allowed": sorted(CONFLICT_POLICIES), "required_action": word('runtime.core.required_action.choose_explicit_import_conflict')},
            exit_code=2,
        )
    conflict_resolutions = value.get("conflictResolutions")

    def merge(current: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        next_state, counts, conflicts = _merge_profiles(
            current,
            profiles,
            str(conflict_policy),
            conflict_resolutions,
        )
        if conflicts and conflict_policy == "abort":
            raise KaizenDenied(
                "DENIED_PROFILE_BUNDLE_CONFLICT",
                {"conflicts": conflicts, "required_action": word('runtime.core.required_action.choose_exactly_imported_workspace_record')},
                exit_code=2,
            )
        return next_state, {
            "status": "OK",
            "action": "import",
            "state": next_state,
            "profileCount": len(profiles),
            **counts,
        }

    return _mutate_workspace_state(merge)
def handle_request(value: object) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise KaizenDenied("DENIED_PROFILE_STORE_REQUEST", {"required_action": word('runtime.core.required_action.send_json_object_stdin')}, exit_code=2)
    action = value.get("action")
    if action == "load":
        return {"status": "OK", "action": "load", "state": load_workspace_state()}
    if action == "save":
        return save_workspace_state(value.get("state"))
    if action == "export":
        return export_bundle(value)
    if action == "inspect-import":
        return inspect_bundle(value)
    if action == "import":
        return import_bundle(value)
    raise KaizenDenied(
        "DENIED_PROFILE_STORE_ACTION",
        {"allowed": ["load", "save", "export", "inspect-import", "import"], "required_action": word('runtime.core.required_action.send_supported_action')},
        exit_code=2,
    )
def profile_store_main(argv: list[str] | None = None) -> int:
    """Internal stdin-only bridge used by the extension host."""
    parser = argparse.ArgumentParser(prog="kaizen.py profile-store", allow_abbrev=False)
    parser.add_argument("--output_json", dest="json", action="store_true", help="emit machine-readable JSON")
    args = parser.parse_args(argv)
    try:
        raw = sys.stdin.buffer.read(MAX_REQUEST_BYTES + 1)
        if len(raw) > MAX_REQUEST_BYTES:
            raise KaizenDenied("DENIED_PROFILE_STORE_REQUEST_TOO_LARGE", {"maxBytes": MAX_REQUEST_BYTES}, exit_code=2)
        if not raw:
            raise KaizenDenied("DENIED_PROFILE_STORE_REQUEST", {"required_action": word('runtime.core.required_action.send_json_object_stdin')}, exit_code=2)
        request = json.loads(raw.decode("utf-8", errors="strict"))
        return emit(handle_request(request), as_json=args.json)
    except (UnicodeDecodeError, json.JSONDecodeError):
        return emit_error(
            {"status": "DENIED", "code": "DENIED_PROFILE_STORE_REQUEST", "required_action": word('runtime.core.required_action.send_valid_utf_json'), "exit_code": 2},
            as_json=args.json,
        )
    except KaizenDenied as denied:
        payload = denied.payload()
        payload["exit_code"] = denied.exit_code
        return emit_error(payload, as_json=args.json)
    except Exception as error:  # noqa: BLE001 (keep the CLI boundary structured without echoing request data)
        return emit_error(
            {"status": "ERROR", "code": "ERROR_PROFILE_STORE", "message": type(error).__name__, "required_action": word('runtime.core.required_action.inspect_profile_storage_configuration'), "exit_code": 1},
            as_json=args.json,
        )
def _mutate_workspace_state(
    mutation: Callable[[dict[str, Any]], tuple[dict[str, Any], dict[str, Any]]],
) -> dict[str, Any]:
    def operation(conn: Any, _attempt: int) -> dict[str, Any]:
        rows = conn.execute(
            "SELECT key, value FROM db_settings WHERE key IN (?, ?)",
            (STATE_KEY_SETTING, STATE_CIPHERTEXT_SETTING),
        ).fetchall()
        settings = {str(key): str(value) for key, value in rows}
        encoded_key = settings.get(STATE_KEY_SETTING)
        key = _decode_workspace_key(encoded_key) if encoded_key is not None else utils.random(SecretBox.KEY_SIZE)
        encrypted = settings.get(STATE_CIPHERTEXT_SETTING)
        current = _decrypt_at_rest(encrypted, key) if encrypted is not None else empty_state()
        next_state, result = mutation(current)
        normalized = normalize_state(next_state)
        encrypted_state = _encrypt_at_rest(normalized, key)
        updated_at = db.now()
        conn.execute(
            "INSERT OR REPLACE INTO db_settings (key, value, updated_at) VALUES (?, ?, ?)",
            (STATE_KEY_SETTING, _b64encode(key), updated_at),
        )
        conn.execute(
            "INSERT OR REPLACE INTO db_settings (key, value, updated_at) VALUES (?, ?, ?)",
            (STATE_CIPHERTEXT_SETTING, encrypted_state, updated_at),
        )
        if "state" in result:
            result["state"] = normalized
        return result

    return db.write_tx(operation)
def _encrypt_at_rest(state: dict[str, Any], key: bytes) -> str:
    plaintext = _canonical_bytes({"format": STATE_FORMAT, "version": FORMAT_VERSION, "state": state})
    envelope = {
        "format": STATE_FORMAT,
        "version": FORMAT_VERSION,
        "cipher": "xsalsa20-poly1305",
        "box": _b64encode(bytes(SecretBox(key).encrypt(plaintext))),
    }
    return json_text(envelope, separators=(",", ":"), sort_keys=True)
def _decrypt_at_rest(encoded: str, key: bytes) -> dict[str, Any]:
    try:
        envelope = json.loads(encoded)
        if not isinstance(envelope, dict) or envelope.get("format") != STATE_FORMAT or envelope.get("version") != FORMAT_VERSION:
            raise ValueError("state envelope")
        if envelope.get("cipher") != "xsalsa20-poly1305":
            raise ValueError("state cipher")
        plaintext = SecretBox(key).decrypt(_b64decode(envelope.get("box"), "state ciphertext"))
        payload = json.loads(plaintext.decode("utf-8", errors="strict"))
        if not isinstance(payload, dict) or payload.get("format") != STATE_FORMAT or payload.get("version") != FORMAT_VERSION:
            raise ValueError("state payload")
        return normalize_state(payload.get("state"))
    except (CryptoError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError) as error:
        raise KaizenDenied(
            "DENIED_PROFILE_STATE_CORRUPT",
            {"required_action": word('runtime.core.required_action.restore_workspace_database_trusted')},
            exit_code=1,
        ) from error
def _decrypt_bundle(source: Path, passphrase: bytes) -> list[dict[str, Any]]:
    from kaizen_components.composer_profile_persistence.conflicts_and_crypto import _validate_transfer_profiles

    try:
        with source.open("rb") as stream:
            data = stream.read(MAX_BUNDLE_BYTES + 1)
    except OSError as error:
        raise KaizenDenied(
            "DENIED_PROFILE_BUNDLE_SOURCE",
            {"path": shown_path(source), "required_action": word('runtime.core.required_action.select_readable_profile_bundle')},
            exit_code=1,
        ) from error
    if not data or len(data) > MAX_BUNDLE_BYTES:
        raise KaizenDenied(
            "DENIED_PROFILE_BUNDLE_SIZE",
            {"maxBytes": MAX_BUNDLE_BYTES, "required_action": word('runtime.core.required_action.select_bounded_agent_profile')},
            exit_code=2,
        )
    try:
        envelope = json.loads(data.decode("utf-8", errors="strict"))
        if not isinstance(envelope, dict) or envelope.get("format") != BUNDLE_FORMAT or envelope.get("version") != FORMAT_VERSION:
            raise ValueError("bundle envelope")
        kdf = envelope.get("kdf")
        cipher = envelope.get("cipher")
        if not isinstance(kdf, dict) or kdf.get("name") != "argon2id":
            raise ValueError("bundle kdf")
        if not isinstance(cipher, dict) or cipher.get("name") != "xsalsa20-poly1305":
            raise ValueError("bundle cipher")
        opslimit = kdf.get("opslimit")
        memlimit = kdf.get("memlimit")
        if opslimit != pwhash.argon2id.OPSLIMIT_INTERACTIVE or memlimit != pwhash.argon2id.MEMLIMIT_INTERACTIVE:
            raise ValueError("bundle kdf bounds")
        salt = _b64decode(kdf.get("salt"), "bundle salt", expected=pwhash.argon2id.SALTBYTES)
        transfer_key = pwhash.argon2id.kdf(SecretBox.KEY_SIZE, passphrase, salt,
                                              opslimit=pwhash.argon2id.OPSLIMIT_INTERACTIVE,
                                              memlimit=pwhash.argon2id.MEMLIMIT_INTERACTIVE)
        plaintext = SecretBox(transfer_key).decrypt(_b64decode(cipher.get("box"), "bundle ciphertext"))
        payload = json.loads(plaintext.decode("utf-8", errors="strict"))
        if not isinstance(payload, dict) or payload.get("format") != BUNDLE_FORMAT or payload.get("version") != FORMAT_VERSION:
            raise ValueError("bundle payload")
        return _validate_transfer_profiles(payload.get("profiles"))
    except (CryptoError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError) as error:
        raise KaizenDenied(
            "DENIED_PROFILE_BUNDLE_AUTH",
            {"required_action": word('runtime.core.required_action.enter_exact_transfer_passphrase')},
            exit_code=2,
        ) from error
def _merge_profiles(
    current: dict[str, Any],
    imported: list[dict[str, Any]],
    policy: str,
    resolution_value: object = None,
) -> tuple[dict[str, Any], dict[str, int], list[dict[str, Any]]]:
    from kaizen_components.composer_profile_persistence.conflicts_and_crypto import (
        _conflict_decisions,
        _profile_conflicts,
    )

    existing = [dict(profile) for profile in current["profiles"]]
    conflicts = _profile_conflicts(existing, imported)
    conflict_by_imported = {row["imported"]["id"]: row for row in conflicts}
    decisions = _conflict_decisions(conflicts, policy, resolution_value)
    conflicting_existing_ids = {
        row["id"]
        for conflict in conflicts
        for row in conflict["existing"]
    }
    chosen_existing_ids: set[str] = set()
    chosen_imported: list[dict[str, Any]] = []
    imported_count = skipped_count = 0
    for candidate in imported:
        conflict = conflict_by_imported.get(candidate["id"])
        if conflict is None:
            chosen_imported.append(dict(candidate))
            imported_count += 1
            continue
        decision = decisions.get(candidate["id"])
        if decision is None:
            # Abort is handled by the caller after this mutation proposal is returned.
            continue
        if decision["choice"] == "existing":
            chosen_existing_ids.add(decision["existingId"])
            skipped_count += 1
            continue
        chosen_imported.append(dict(candidate))
        imported_count += 1
    retained = [
        row for row in existing
        if row["id"] not in conflicting_existing_ids or row["id"] in chosen_existing_ids
    ]
    replaced_count = len(conflicting_existing_ids - chosen_existing_ids)
    next_state = normalize_state({**current, "profiles": [*retained, *chosen_imported]})
    return next_state, {"importedCount": imported_count, "skippedCount": skipped_count, "replacedCount": replaced_count}, conflicts
