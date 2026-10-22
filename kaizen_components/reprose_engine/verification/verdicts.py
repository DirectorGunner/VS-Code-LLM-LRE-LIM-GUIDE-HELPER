"""Verdict constants, finding and policy records, and the verification result projection."""

from __future__ import annotations

import hashlib
import hmac
from collections.abc import Mapping
from collections.abc import Sequence
from dataclasses import dataclass
from dataclasses import field
from types import MappingProxyType
from typing import Any
from kaizen_components.language_text import word
from .unicode_tables import _MOJIBAKE_MARKERS


VERIFIER_VERSION = "reprose-verify"


RESULT_SCHEMA_VERSION = 1


VERDICT_REJECT = "REJECT"


VERDICT_SEMANTIC_REVIEW_REQUIRED = "SEMANTIC_REVIEW_REQUIRED"


VERDICT_DETERMINISTIC_PASS = "DETERMINISTIC_PASS"


@dataclass(frozen=True, slots=True)
class Finding:
    """One deterministic blocker or non-blocking review requirement."""

    category: str
    code: str
    message: str
    blocking: bool = True
    span_id: str | None = None
    details: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        value: dict[str, Any] = {
            "category": self.category,
            "code": self.code,
            "blocking": self.blocking,
            "message": self.message,
        }
        if self.span_id is not None:
            value["span_id"] = self.span_id
        if self.details:
            value["details"] = _json_friendly(dict(self.details))
        return value


@dataclass(frozen=True, slots=True)
class VerificationPolicy:
    """Deterministic policy knobs; campaign defaults mirror policy.json."""

    verbatim_run_words: int = 13
    repeat_word_run: int = 3
    low_diversity_window: int = 16
    low_diversity_max_unique_ratio: float = 0.30
    low_diversity_min_dominant_ratio: float = 0.35
    functional_path_patterns: tuple[str, ...] = ()
    suspicious_literals: tuple[str, ...] = ("\ufffd",)
    mojibake_markers: tuple[str, ...] = _MOJIBAKE_MARKERS

    def __post_init__(self) -> None:
        if type(self.verbatim_run_words) is not int:
            raise TypeError("verbatim_run_words must be an integer")
        if type(self.repeat_word_run) is not int:
            raise TypeError("repeat_word_run must be an integer")
        if type(self.low_diversity_window) is not int:
            raise TypeError("low_diversity_window must be an integer")
        if type(self.low_diversity_max_unique_ratio) not in {int, float}:
            raise TypeError("low_diversity_max_unique_ratio must be numeric")
        if type(self.low_diversity_min_dominant_ratio) not in {int, float}:
            raise TypeError("low_diversity_min_dominant_ratio must be numeric")
        if self.verbatim_run_words < 1:
            raise ValueError("verbatim_run_words must be positive")
        if self.repeat_word_run < 2:
            raise ValueError("repeat_word_run must be at least 2")
        if self.low_diversity_window < 4:
            raise ValueError("low_diversity_window must be at least 4")
        if not 0.0 < self.low_diversity_max_unique_ratio <= 1.0:
            raise ValueError("low_diversity_max_unique_ratio must be in (0, 1]")
        if not 0.0 < self.low_diversity_min_dominant_ratio <= 1.0:
            raise ValueError("low_diversity_min_dominant_ratio must be in (0, 1]")
        for name, values in (
            ("functional_path_patterns", self.functional_path_patterns),
            ("suspicious_literals", self.suspicious_literals),
            ("mojibake_markers", self.mojibake_markers),
        ):
            if (
                type(values) is not tuple
                or any(type(item) is not str or not item for item in values)
                or len(values) != len(set(values))
            ):
                raise TypeError(
                    f"{name} must be a unique tuple of nonempty strings"
                )
        if "\ufffd" not in self.suspicious_literals:
            raise ValueError("suspicious_literals may not remove U+FFFD")
        if not set(_MOJIBAKE_MARKERS) <= set(self.mojibake_markers):
            raise ValueError("mojibake_markers may not remove campaign markers")


@dataclass(frozen=True, slots=True)
class VerificationResult:
    """Pure verification evidence.  This object is never a completion record."""

    verdict: str
    rel: str
    source_sha256: str | None
    expected_source_sha256: str | None
    candidate_sha256: str | None
    rendered_sha256: str | None
    rendered_bytes: bytes | None
    blocking: tuple[Finding, ...]
    review: tuple[Finding, ...]
    changed_span_ids: tuple[str, ...]
    patched_span_ids: tuple[str, ...]
    verifier_version: str = VERIFIER_VERSION
    schema_version: int = RESULT_SCHEMA_VERSION

    @property
    def deterministic_ok(self) -> bool:
        return not self.blocking

    @property
    def requires_semantic_review(self) -> bool:
        return self.verdict == VERDICT_SEMANTIC_REVIEW_REQUIRED

    @property
    def blocking_codes(self) -> tuple[str, ...]:
        return tuple(item.code for item in self.blocking)

    def to_dict(self, *, include_rendered_bytes: bool = True) -> dict[str, Any]:
        """Return a stable structured representation.

        ``rendered_bytes`` is retained by default because the coordinator must
        bind the exact verified bytes.  Pass ``include_rendered_bytes=False``
        before JSON serialization; the SHA-256 and size remain present.
        """

        value: dict[str, Any] = {
            "schema_version": self.schema_version,
            "verifier_version": self.verifier_version,
            "verdict": self.verdict,
            "deterministic_ok": self.deterministic_ok,
            "acceptance": None,
            "rel": self.rel,
            "source_sha256": self.source_sha256,
            "expected_source_sha256": self.expected_source_sha256,
            "candidate_sha256": self.candidate_sha256,
            "rendered_sha256": self.rendered_sha256,
            "rendered_size": (
                len(self.rendered_bytes) if self.rendered_bytes is not None else None
            ),
            "patched_span_ids": list(self.patched_span_ids),
            "changed_span_ids": list(self.changed_span_ids),
            "blocking_codes": list(self.blocking_codes),
            "blocking": [item.to_dict() for item in self.blocking],
            "review": [item.to_dict() for item in self.review],
        }
        if include_rendered_bytes:
            value["rendered_bytes"] = self.rendered_bytes
        return value


@dataclass(frozen=True, slots=True)
class _Patch:
    span_id: str
    replacement_text: str


@dataclass(frozen=True, slots=True)
class _SpanView:
    span_id: str
    kind: str
    start: int
    end: int
    text: str
    line_index: int
    cell_index: int | None


@dataclass(frozen=True, slots=True)
class _OwnedMarkdownRange:
    start: int
    end: int
    line_index: int
    line_end_index: int
    cell_index: int | None
    kind: str


@dataclass(frozen=True, slots=True)
class _CriticalToken:
    kind: str
    value: str
    start: int
    end: int

    @property
    def key(self) -> tuple[str, str]:
        return (self.kind, self.value)


class _DuplicateJSONKey(ValueError):
    pass


def _exact_text_equal(left: str, right: str) -> bool:
    """Compare built-in strings by encoded bytes, bypassing overloaded equality."""

    if type(left) is not str or type(right) is not str:
        return False
    return hmac.compare_digest(
        left.encode("utf-8", errors="strict"),
        right.encode("utf-8", errors="strict"),
    )


def _exact_bytes_equal(left: bytes, right: bytes) -> bool:
    """Compare built-in bytes without dispatching to a subclass ``__eq__``."""

    if type(left) is not bytes or type(right) is not bytes:
        return False
    return hmac.compare_digest(left, right)


def _exception_text(exc: BaseException) -> str:
    text = str(exc)
    return f"{type(exc).__name__}: {text}" if text else type(exc).__name__


def _finding(
    category: str,
    code: str,
    message: str,
    *,
    span_id: str | None = None,
    **details: Any,
) -> Finding:
    return Finding(
        category=category,
        code=code,
        message=message,
        blocking=True,
        span_id=span_id,
        details=MappingProxyType(details),
    )


def _make_result(
    *,
    rel: str,
    actual_source_hash: str | None,
    expected_source_hash: str | None,
    candidate_sha256: str | None,
    rendered_raw: bytes | None,
    source_raw_for_change: bytes | None,
    blocking: Sequence[Finding],
    review: Sequence[Finding],
    changed_ids: Sequence[str],
    patched_ids: Sequence[str],
    rendered_hash: str | None = None,
    candidate_raw_for_change: bytes | None = None,
) -> VerificationResult:
    blockers = tuple(blocking)
    if rendered_hash is None and rendered_raw is not None:
        rendered_hash = hashlib.sha256(rendered_raw).hexdigest()
    reviews_list = list(review)
    content_changed = bool(changed_ids)
    semantic_raw = (
        candidate_raw_for_change
        if candidate_raw_for_change is not None
        else rendered_raw
    )
    if (
        semantic_raw is not None
        and source_raw_for_change is not None
        and not _exact_bytes_equal(semantic_raw, source_raw_for_change)
    ):
        content_changed = True
    if (
        semantic_raw is not None
        and actual_source_hash is not None
        and type(actual_source_hash) is str
        and not hmac.compare_digest(
            hashlib.sha256(semantic_raw).hexdigest(), actual_source_hash
        )
    ):
        content_changed = True
    if content_changed and not reviews_list:
        reviews_list.append(
            Finding(
                category="SEM",
                code="SEM_REVIEW_REQUIRED",
                message=(
                    word('runtime.reprose_engine.answer.changed_content_requires_independent')
                ),
                blocking=False,
                details=MappingProxyType({"span_ids": list(changed_ids)}),
            )
        )
    reviews = tuple(reviews_list)
    if blockers:
        verdict = VERDICT_REJECT
    elif reviews:
        verdict = VERDICT_SEMANTIC_REVIEW_REQUIRED
    else:
        verdict = VERDICT_DETERMINISTIC_PASS
    return VerificationResult(
        verdict=verdict,
        rel=rel,
        source_sha256=actual_source_hash,
        expected_source_sha256=expected_source_hash,
        candidate_sha256=candidate_sha256,
        rendered_sha256=rendered_hash,
        rendered_bytes=rendered_raw,
        blocking=blockers,
        review=reviews,
        changed_span_ids=tuple(changed_ids),
        patched_span_ids=tuple(patched_ids),
    )


def _json_friendly(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {str(key): _json_friendly(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return [_json_friendly(item) for item in value]
    if isinstance(value, list):
        return [_json_friendly(item) for item in value]
    return value


__all__ = [
    "Finding",
    "VerificationPolicy",
    "VerificationResult",
    "_CriticalToken",
    "_DuplicateJSONKey",
    "_OwnedMarkdownRange",
    "_Patch",
    "_SpanView",
    "_exact_bytes_equal",
    "_exact_text_equal",
    "_exception_text",
    "_finding",
    "_make_result",
]
