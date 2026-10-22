"""Model execution usage and cost records."""

from __future__ import annotations

from typing import Any, NoReturn

from kaizen_components.json_text import json_text
from kaizen_components.language_text import word
from .db import write_tx
from .denials import KaizenDenied
from .model_execution_records import _fetch_model_execution_conn


_COST_BASES = frozenset({"rate_card", "local_no_currency", "unavailable"})


_RATE_CARD_FIELDS = frozenset({"prompt_per_1k", "completion_per_1k", "currency"})


_TELEMETRY_COLUMNS = (
    "prompt_tokens", "completion_tokens", "total_tokens", "latency_ms",
    "cost", "cost_basis", "cost_rate",
)


def _telemetry_deny(code: str, **fields: Any) -> NoReturn:
    raise KaizenDenied(code, fields, exit_code=2)


def record_model_execution_telemetry_conn(
    conn: Any,
    model_execution_id: str,
    *,
    provider_usage: dict[str, Any] | None,
    latency_ms: int,
    cost_basis: str,
    rate_card: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Counts from the provider response, duration from measurement.

    Trusted call sites only: no command payload reaches this signature, under the same
    rule that forbids caller-asserted provenance. Telemetry is write-once, cost is never
    invented, and the exact rate used is frozen on the row so a later rate change cannot
    alter history. No payload of any kind is representable here: the inputs are counts,
    one duration, one basis token, and one bounded numeric rate card.
    """

    if not isinstance(latency_ms, int) or isinstance(latency_ms, bool) or latency_ms < 0:
        _telemetry_deny("DENIED_TELEMETRY_VALUE", field="latency_ms",
                        expected=word('runtime.core.answer.measured_non_negative_integer'))
    if cost_basis not in _COST_BASES:
        _telemetry_deny("DENIED_TELEMETRY_COST_BASIS", cost_basis=cost_basis,
                        allowed=sorted(_COST_BASES))
    usage = provider_usage if isinstance(provider_usage, dict) else {}
    tokens: dict[str, int | None] = {}
    for field in ("prompt_tokens", "completion_tokens", "total_tokens"):
        value = usage.get(field)
        if value is None:
            tokens[field] = None
        elif isinstance(value, int) and not isinstance(value, bool) and value >= 0:
            tokens[field] = value
        else:
            _telemetry_deny("DENIED_TELEMETRY_VALUE", field=field,
                            expected=word('runtime.core.answer.provider_reported_non_negative'))
    prompt, completion = tokens["prompt_tokens"], tokens["completion_tokens"]
    if tokens["total_tokens"] is None and prompt is not None and completion is not None:
        tokens["total_tokens"] = prompt + completion

    cost: float | None = None
    cost_rate: str | None = None
    if cost_basis == "rate_card":
        if not isinstance(rate_card, dict) or set(rate_card) != _RATE_CARD_FIELDS:
            _telemetry_deny(
                "DENIED_TELEMETRY_RATE_CARD",
                expected_fields=sorted(_RATE_CARD_FIELDS),
                required_action=word('runtime.core.required_action.supply_exact_metered_rate'),
            )
        prompt_rate, completion_rate = rate_card["prompt_per_1k"], rate_card["completion_per_1k"]
        currency = rate_card["currency"]
        if (not isinstance(prompt_rate, (int, float)) or isinstance(prompt_rate, bool)
                or not isinstance(completion_rate, (int, float))
                or isinstance(completion_rate, bool)
                or prompt_rate < 0 or completion_rate < 0
                or not isinstance(currency, str) or not 1 <= len(currency) <= 8):
            _telemetry_deny("DENIED_TELEMETRY_RATE_CARD",
                            required_action=word('runtime.core.required_action.rates_non_negative_numbers'))
        if tokens["prompt_tokens"] is None or tokens["completion_tokens"] is None:
            _telemetry_deny(
                "DENIED_TELEMETRY_COST_UNDERIVABLE",
                required_action=word('runtime.core.required_action.number_never_invented_metered'),
            )
        cost = (tokens["prompt_tokens"] / 1000.0) * float(prompt_rate) + (
            tokens["completion_tokens"] / 1000.0
        ) * float(completion_rate)
        cost_rate = json_text({"prompt_per_1k": prompt_rate, "completion_per_1k": completion_rate,
             "currency": currency}, sort_keys=True)
    elif rate_card is not None:
        _telemetry_deny("DENIED_TELEMETRY_RATE_CARD",
                        required_action=word('runtime.core.required_action.basis_carries_rate_card', cost_basis=cost_basis))

    record = _fetch_model_execution_conn(conn, model_execution_id)
    if record is None:
        raise KaizenDenied(
            "DENIED_RECORD_NOT_FOUND",
            {"id": model_execution_id, "table": "model_execution"},
            exit_code=1,
        )
    updated = conn.execute(
        "UPDATE model_execution SET prompt_tokens=?, completion_tokens=?, total_tokens=?, "
        "latency_ms=?, cost=?, cost_basis=?, cost_rate=? "
        "WHERE id=? AND prompt_tokens IS NULL AND completion_tokens IS NULL "
        "AND total_tokens IS NULL AND latency_ms IS NULL AND cost IS NULL "
        "AND cost_basis IS NULL",
        (tokens["prompt_tokens"], tokens["completion_tokens"], tokens["total_tokens"],
         latency_ms, cost, cost_basis, cost_rate, model_execution_id),
    )
    if getattr(updated, "rowcount", 1) != 1:
        _telemetry_deny(
            "DENIED_TELEMETRY_ALREADY_RECORDED",
            model_execution_id=model_execution_id,
            required_action=word('runtime.core.required_action.telemetry_write_once_rate'),
        )
    return {
        "model_execution_id": model_execution_id,
        **tokens,
        "latency_ms": latency_ms,
        "cost": cost,
        "cost_basis": cost_basis,
        "cost_rate": cost_rate,
    }


def record_model_execution_telemetry(
    model_execution_id: str,
    *,
    provider_usage: dict[str, Any] | None,
    latency_ms: int,
    cost_basis: str,
    rate_card: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Public transaction wrapper for the trusted telemetry recording service."""

    return write_tx(
        lambda conn, _attempt: record_model_execution_telemetry_conn(
            conn, model_execution_id, provider_usage=provider_usage,
            latency_ms=latency_ms, cost_basis=cost_basis, rate_card=rate_card,
        )
    )
