"""Semantic model-identity parser for native Codex JSONL records."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from kaizen_components.language_text import word
from .contracts import JsonlParserDriftError, ModelObservation


def _drift(*, code: str, source_line: int, detail: str) -> JsonlParserDriftError:
    return JsonlParserDriftError(
        provider="codex",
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


def parse_turn_model(
    record: Mapping[str, Any],
    *,
    source_line: int,
) -> ModelObservation | None:
    """Parse one Codex turn_context model; return None for another record type."""
    if source_line < 1:
        raise ValueError("source_line must be at least 1")
    if record.get("type") != "turn_context":
        return None
    payload = record.get("payload")
    if not isinstance(payload, Mapping):
        raise _drift(
            code="turn_context_payload",
            source_line=source_line,
            detail=word('runtime.orchestration.answer.turn_context_payload_object'),
        )
    turn_id = _optional_text(
        payload.get("turn_id"),
        code="turn_id",
        source_line=source_line,
        field="turn_context.payload.turn_id",
    )
    if turn_id is None:
        raise _drift(
            code="turn_id",
            source_line=source_line,
            detail=word('runtime.orchestration.answer.turn_context_payload_id'),
        )
    primary = _optional_text(
        payload.get("model"),
        code="model_value",
        source_line=source_line,
        field="turn_context.payload.model",
    )
    collaboration = payload.get("collaboration_mode")
    if collaboration is not None and not isinstance(collaboration, Mapping):
        raise _drift(
            code="collaboration_mode",
            source_line=source_line,
            detail=word('runtime.orchestration.answer.turn_context_payload_collaboration'),
        )
    settings = collaboration.get("settings") if isinstance(collaboration, Mapping) else None
    if settings is not None and not isinstance(settings, Mapping):
        raise _drift(
            code="collaboration_settings",
            source_line=source_line,
            detail=word('runtime.orchestration.answer.turn_context_payload_collaboration_mode'),
        )
    mirror = _optional_text(
        settings.get("model") if isinstance(settings, Mapping) else None,
        code="settings_model_value",
        source_line=source_line,
        field="turn_context.payload.collaboration_mode.settings.model",
    )
    if primary is not None and mirror is not None and primary != mirror:
        raise _drift(
            code="model_conflict",
            source_line=source_line,
            detail=word('runtime.orchestration.answer.payload_model_collaboration_settings'),
        )
    model = primary or mirror
    if model is None:
        raise _drift(
            code="model_missing",
            source_line=source_line,
            detail=word('runtime.orchestration.answer.model_exists_known_turn'),
        )
    model_path = (
        "$.payload.model"
        if primary is not None
        else "$.payload.collaboration_mode.settings.model"
    )
    return ModelObservation.create(
        provider="codex",
        native_scope_id=turn_id,
        model=model,
        model_json_path=model_path,
        source_line=source_line,
    )
