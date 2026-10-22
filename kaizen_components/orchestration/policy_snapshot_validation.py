"""Bounded per-conversation policy-snapshot validation.

The resume path validates a stored immutable policy snapshot against the
session's profile hash, engine, and permission mode before rehydrating it.
"""

from __future__ import annotations

import json
from typing import Any

from kaizen_components.json_text import json_text
from kaizen_components.language_text import word
from ..denials import KaizenDenied
from ..redaction import scan_for_secrets

_POLICY_SNAPSHOT_MAX_BYTES = 1 << 20


def validate_policy_snapshot(value: Any, expected_hash: Any, expected_engine: Any,
                             expected_mode: Any) -> str:
    """Validate one bounded packed policy snapshot before hashing or persistence."""

    if not isinstance(value, str) or not value or len(value.encode("utf-8")) > _POLICY_SNAPSHOT_MAX_BYTES:
        raise KaizenDenied(
            "DENIED_POLICY_SNAPSHOT_INVALID",
            {"required_action": word('runtime.orchestration.required_action.policy_snapshot_bounded_canonical')},
            exit_code=2,
        )
    try:
        payload = json.loads(value)
        from . import policy

        snapshot = policy.snapshot_from_json(value)
        canonical_snapshot = policy.snapshot_to_json(snapshot)
        canonical_fields = json.loads(canonical_snapshot)
        supplied_snapshot = json_text({key: payload[key] for key in canonical_fields}, sort_keys=True)
        computed = policy.compute_profile_hash(
            snapshot.engine,
            snapshot.permission_mode,
            snapshot.workspace_root,
            snapshot.designated_write_roots,
            snapshot.rule_dicts(),
            permission_mode_version=snapshot.permission_mode_version,
            protected_path_version=snapshot.protected_path_version,
        )
    except (KeyError, TypeError, ValueError, UnicodeError) as error:
        raise KaizenDenied(
            "DENIED_POLICY_SNAPSHOT_INVALID",
            {"required_action": word('runtime.orchestration.required_action.policy_snapshot_valid_immutable')},
            exit_code=2,
        ) from error
    allowed = {
        "engine", "permission_mode", "workspace_root", "designated_write_roots", "rules",
        "protected_paths", "vendor_config_paths", "permission_mode_version",
        "protected_path_version", "profile_hash", "client_features", "profile_continuation",
    }
    if not isinstance(payload, dict) or not set(payload).issubset(allowed) \
            or supplied_snapshot != canonical_snapshot \
            or computed != snapshot.profile_hash \
            or not isinstance(expected_hash, str) or expected_hash != snapshot.profile_hash \
            or not isinstance(expected_engine, str) or expected_engine != snapshot.engine \
            or not isinstance(expected_mode, str) or expected_mode != snapshot.permission_mode \
            or ("profile_continuation" in payload and payload["profile_continuation"] is not True):
        raise KaizenDenied(
            "DENIED_POLICY_SNAPSHOT_INVALID",
            {"required_action": word('runtime.orchestration.required_action.policy_snapshot_match_run')},
            exit_code=2,
        )
    features = payload.get("client_features")
    if features is not None and (
        not isinstance(features, dict)
        or any(not isinstance(key, str) or not isinstance(flag, bool) for key, flag in features.items())
    ):
        raise KaizenDenied(
            "DENIED_POLICY_SNAPSHOT_INVALID",
            {"required_action": word('runtime.orchestration.required_action.policy_snapshot_client_features')},
            exit_code=2,
        )
    # Policy paths intentionally preserve the exact cross-machine boundary, including path-prefix
    # rules. Reject every secret class except the two personal-path labels used by generic traces.
    redaction_payload = {
        "engine": snapshot.engine,
        "permission_mode": snapshot.permission_mode,
        "rules": snapshot.rule_dicts(),
        "client_features": features or {},
    }
    hits = sorted(set(scan_for_secrets(json_text(redaction_payload))) - {
        "user_home_path", "posix_home_path",
    })
    if hits:
        raise KaizenDenied(
            "DENIED_TRACE_REDACTION",
            {"fields": {"policy_snapshot": hits},
             "required_action": word('runtime.orchestration.required_action.remove_secrets_policy_path')},
            exit_code=2,
        )
    return value


__all__ = ["validate_policy_snapshot"]
