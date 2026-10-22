"""Shared immutable values and fail-closed errors for JSONL parsers."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
from typing import Literal


ProviderName = Literal["codex", "claude"]


class JsonlParserDriftError(ValueError):
    """A known provider record no longer satisfies its parser contract."""

    def __init__(
        self,
        *,
        provider: ProviderName,
        code: str,
        source_line: int,
        detail: str,
    ) -> None:
        self.provider = provider
        self.code = code
        self.source_line = source_line
        self.detail = detail
        super().__init__(
            f"{provider} JSONL parser drift [{code}] at source line {source_line}: {detail}"
        )


@dataclass(frozen=True, slots=True)
class ModelObservation:
    """Exact model identity observed in one native provider record."""

    provider: ProviderName
    native_scope_id: str
    model: str
    model_json_path: str
    source_line: int
    value_sha256: str
    service_tier: str | None = None
    service_tier_json_path: str | None = None

    @classmethod
    def create(
        cls,
        *,
        provider: ProviderName,
        native_scope_id: str,
        model: str,
        model_json_path: str,
        source_line: int,
        service_tier: str | None = None,
        service_tier_json_path: str | None = None,
    ) -> ModelObservation:
        return cls(
            provider=provider,
            native_scope_id=native_scope_id,
            model=model,
            model_json_path=model_json_path,
            source_line=source_line,
            value_sha256=hashlib.sha256(model.encode("utf-8")).hexdigest(),
            service_tier=service_tier,
            service_tier_json_path=service_tier_json_path,
        )

    def attribution_dict(self) -> dict[str, str | int]:
        """Return the bounded attribution shape used by current work artifacts."""
        return {
            "json_path": self.model_json_path,
            "source_line": self.source_line,
            "value_sha256": self.value_sha256,
        }
