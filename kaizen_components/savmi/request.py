"""Savmi request."""
from __future__ import annotations

from kaizen_components.language_text import flag

from types import SimpleNamespace
from typing import Any
from kaizen_components.denials import KaizenDenied
from kaizen_components.savmi.catalogue import word


class PreparedOptions(dict):
    """One leaf's options and lazily loaded payload; private state never enters the wire mapping."""

    def __init__(self, leaf, options: dict):
        super().__init__(options)
        self.leaf = leaf
        self.payload: dict[str, Any] | None = None


def prepare_options(leaf, options: dict) -> PreparedOptions:
    from kaizen_components.savmi.choice_translation import normalize_options

    if isinstance(options, PreparedOptions):
        assert options.leaf == leaf
        return options
    return normalize_options(leaf, PreparedOptions(leaf, options))


def _payload_args(options: dict) -> SimpleNamespace:
    return SimpleNamespace(
        payload_json=None,
        payload_json_file=options.get("--input_json"),
    )


def _merge_set_options(options: dict, payload: dict[str, Any]) -> dict[str, Any]:
    """Fold repeated ``--set key=value`` pairs into the request payload.

    Only leaves in ``SET_ADMITTED_LEAVES`` declare ``--set``, so a payload assembled this way is
    scalar-only and all-string by construction; no type syntax or coercion is needed or offered.
    ``--set`` and ``--input_json`` are mutually exclusive so one invocation always has exactly one
    payload authority, which is the same reason the contract refuses a second editable authority
    over ``configuration.toml``.
    """

    pairs = options.get("--set") or ()
    if not pairs:
        return payload
    if options.get("--input_json"):
        raise KaizenDenied(
            "DENIED_PAYLOAD_CHANNEL_CONFLICT",
            {"required_action": word("request.channel_conflict")},
            exit_code=2,
        )
    merged: dict[str, Any] = {}
    for pair in pairs:
        key, separator, value = str(pair).partition("=")
        key = key.strip()
        if not separator or not key:
            raise KaizenDenied(
                "DENIED_SET_PAIR_INVALID",
                {"pair": pair, "required_action": word("request.set_pair")},
                exit_code=2,
            )
        if key in merged:
            raise KaizenDenied(
                "DENIED_SET_KEY_DUPLICATE",
                {"key": key, "required_action": word("request.set_duplicate")},
                exit_code=2,
            )
        merged[key] = value
    return merged


def _payload(options: dict) -> dict[str, Any]:
    from kaizen_components.planning_support import load_payload
    from kaizen_components.savmi.input_translation import normalize_payload

    if isinstance(options, PreparedOptions) and options.payload is not None:
        return options.payload
    payload = _merge_set_options(options, load_payload(_payload_args(options)))
    if isinstance(options, PreparedOptions):
        payload = normalize_payload(options.leaf, payload)
        options.payload = payload
    return payload


def _identifier(leaf, options: dict) -> str:
    value = options.get("--id")
    if not value:
        raise KaizenDenied(
            "DENIED_ID_REQUIRED",
            {"leaf": f"{leaf.family} {leaf.area} {leaf.verb}",
             "required_action": word('runtime.savmi.request.id_required', flag_id=flag('--id'))},
            exit_code=2,
        )
    return value


def _limit(options: dict) -> int | None:
    raw = options.get("--limit")
    if raw is None:
        return None
    try:
        value = int(raw)
    except ValueError:
        value = -1
    if value < 1:
        raise KaizenDenied(
            "DENIED_FLAG_VALUE_INVALID",
            {"flag": "--limit", "value": raw,
             "required_action": word('runtime.savmi.request.limit_positive', flag_limit=flag('--limit'))},
            exit_code=2,
        )
    return value


def _required_field(payload: dict, field: str, leaf) -> str:
    value = payload.get(field)
    if not isinstance(value, str) or not value.strip():
        raise KaizenDenied(
            "DENIED_REQUIRED_FIELDS",
            {"fields": [field], "leaf": f"{leaf.family} {leaf.area} {leaf.verb}",
             "required_action": word('runtime.savmi.request.field_required', field=field, flag_input_json=flag('--input_json'))},
            exit_code=2,
        )
    return value


def _reject_extra(payload: dict, allowed: tuple[str, ...]) -> None:
    """Deny fields outside the leaf's set."""

    extra = sorted(set(payload) - set(allowed))
    if extra:
        raise KaizenDenied(
            "DENIED_UNKNOWN_FIELDS",
            {"fields": extra, "allowed": sorted(allowed),
             "required_action": word('runtime.savmi.request.unknown_fields')},
            exit_code=2,
        )





from types import SimpleNamespace
from typing import Any



def _namespace(payload: dict, fields: tuple[str, ...], **extra: Any) -> SimpleNamespace:
    _reject_extra(payload, fields)
    values = {field: payload.get(field) for field in fields}
    values.update(extra)
    values.setdefault("test", False)
    return SimpleNamespace(**values)



