"""Semantic model-identity parser for native Claude JSONL records."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from kaizen_components.language_text import word
from .contracts import JsonlParserDriftError, ModelObservation


def _drift(*, code: str, source_line: int, detail: str) -> JsonlParserDriftError:
    return JsonlParserDriftError(
        provider="claude",
        code=code,
        source_line=source_line,
        detail=detail,
    )


def _optional_text(
    value: object,
    *,
    code: str,
    source_line: int,
    field: str,
) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise _drift(
            code=code,
            source_line=source_line,
            detail=word('runtime.orchestration.answer.non_empty_text_present', field=field),
        )
    return value


def parse_assistant_model(
    record: Mapping[str, Any],
    *,
    source_line: int,
) -> ModelObservation | None:
    """Parse one Claude assistant model; return None for another record type."""
    if source_line < 1:
        raise ValueError("source_line must be at least 1")
    if record.get("type") != "assistant":
        return None
    message = record.get("message")
    if not isinstance(message, Mapping):
        raise _drift(
            code="assistant_message",
            source_line=source_line,
            detail=word('runtime.orchestration.answer.assistant_message_object'),
        )
    model = _optional_text(
        message.get("model"),
        code="model_value",
        source_line=source_line,
        field="assistant.message.model",
    )
    if model is None:
        raise _drift(
            code="model_missing",
            source_line=source_line,
            detail=word('runtime.orchestration.answer.assistant_message_model_required'),
        )
    native_scope_id = _optional_text(
        message.get("id"),
        code="message_id",
        source_line=source_line,
        field="assistant.message.id",
    ) or _optional_text(
        record.get("uuid"),
        code="record_uuid",
        source_line=source_line,
        field="assistant.uuid",
    )
    if native_scope_id is None:
        raise _drift(
            code="native_scope_id",
            source_line=source_line,
            detail=word('runtime.orchestration.answer.assistant_message_id_uuid'),
        )
    usage = message.get("usage")
    if usage is not None and not isinstance(usage, Mapping):
        raise _drift(
            code="usage",
            source_line=source_line,
            detail=word('runtime.orchestration.answer.assistant_message_usage_object'),
        )
    service_tier = _optional_text(
        usage.get("service_tier") if isinstance(usage, Mapping) else None,
        code="service_tier_value",
        source_line=source_line,
        field="assistant.message.usage.service_tier",
    )
    return ModelObservation.create(
        provider="claude",
        native_scope_id=native_scope_id,
        model=model,
        model_json_path="$.message.model",
        source_line=source_line,
        service_tier=service_tier,
        service_tier_json_path=(
            "$.message.usage.service_tier" if service_tier is not None else None
        ),
    )
