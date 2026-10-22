"""Resolve the verification policy and the narrative spans one file requires a rewrite for."""

from __future__ import annotations

from kaizen_components.paths import shown_error, shown_path
from kaizen_components.language_text import word
from ..classification.catalog import pattern as content_pattern

import json
import re
from hashlib import sha256
from typing import Any
from typing import Collection
from typing import Mapping
from ..markdown.declaration_syntax import (
    is_function_head_fragment,
    is_standalone_function_declaration,
)
from .configuration import (
    Campaign,
    span_source_ref,
    PipelineError,
    _plain_file,
    _required_hash,
)
from .configuration_files import _duplicate_rejecting_object, _reject_constant


_CPP_IDENTIFIER_PATTERN = r"[A-Za-z_][A-Za-z0-9_]*"


_ENUM_VALUE_PATTERN = (
    rf"(?:[-+]?\d+(?:\.\d+)?|"
    rf"{_CPP_IDENTIFIER_PATTERN}(?:::{_CPP_IDENTIFIER_PATTERN})*|"
    rf'\({_CPP_IDENTIFIER_PATTERN}[ \t]*=[ \t]*"[^"\\\r\n]*"\))'
)


_ENUM_MEMBER_PATTERN = (
    rf"{_CPP_IDENTIFIER_PATTERN}"
    rf"(?:[ \t]*=[ \t]*{_ENUM_VALUE_PATTERN})?"
)


_FLATTENED_NAMESPACE_ENUM_RE = re.compile(
    rf"^[ \t]*namespace[ \t]+{_CPP_IDENTIFIER_PATTERN}[ \t]*\{{[ \t]*"
    rf"enum[ \t]+{_CPP_IDENTIFIER_PATTERN}[ \t]*\{{[ \t]*"
    rf"{_ENUM_MEMBER_PATTERN}"
    rf"(?:[ \t]*,[ \t]*{_ENUM_MEMBER_PATTERN})*[ \t]*,?[ \t]*"
    rf"\}}[ \t]*\}}[ \t]*$"
)


def _verification_policy(campaign: Campaign) -> Mapping[str, Any]:
    path = _plain_file(campaign.policy_path, label=word('runtime.reprose_engine.campaign.answer.verification_policy'))
    expected = _required_hash(
        campaign.raw.get("policy_sha256"), label="policy_sha256"
    )
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise PipelineError(f"cannot read verification policy {shown_path(path)}: {shown_error(exc)}") from exc
    actual = sha256(raw).hexdigest()
    if actual != expected:
        raise PipelineError(
            f"policy hash mismatch: expected {expected}, got {actual}"
        )
    try:
        value = json.loads(
            raw.decode("utf-8", errors="strict"),
            object_pairs_hook=_duplicate_rejecting_object,
            parse_constant=_reject_constant,
        )
    except (UnicodeError, ValueError, json.JSONDecodeError) as exc:
        raise PipelineError(f"cannot load strict JSON from {shown_path(path)}: {shown_error(exc)}") from exc
    if not isinstance(value, Mapping):
        raise PipelineError("verification policy must be a JSON object")
    return value


def _looks_like_functional_assignment_text(value: str) -> bool:
    """Reject C++ fragments from the authoring surface.

    The Markdown parser is the primary owner of editable ranges.  This small,
    backstop exists so a parser regression becomes a
    packet-preflight error instead of model work.  Patterns are fully anchored
    or require strong C++ punctuation signals; ordinary narrative mentions of
    class, struct, union, enum, or template remain eligible. Function parameters
    use the canonical declaration classifier so narrative parentheses agree.
    """

    stripped = value.strip()
    if not stripped:
        return False
    if content_pattern("cpp.predicate.87970f2482e26fde").fullmatch(stripped):
        return True
    if _FLATTENED_NAMESPACE_ENUM_RE.fullmatch(stripped) is not None:
        return True
    if content_pattern("cpp.predicate.4a0ea00278810c8f").fullmatch(stripped):
        return True
    if content_pattern("cpp.predicate.e18344748b88e052").fullmatch(stripped):
        return True
    if content_pattern("cpp.predicate.e0c3968ad29e19d3").fullmatch(stripped):
        return True
    if is_standalone_function_declaration(stripped) or is_function_head_fragment(stripped):
        return True
    if content_pattern("cpp.predicate.592e6b0778dc7344").fullmatch(stripped):
        return True
    if content_pattern("cpp.predicate.5142ea3a2dcc87c7").fullmatch(stripped):
        return True
    if content_pattern("cpp.predicate.17ba7faa25a78bdf").fullmatch(stripped):
        return True
    if content_pattern("cpp.predicate.f241b81877b6d6a2").fullmatch(stripped):
        return True
    return bool(
        content_pattern("cpp.predicate.cf4af99884beca15").match(stripped)
        and any(signal in stripped for signal in ("<", ">", "{", "}", ":", ";"))
    ) or bool(
        stripped.startswith("namespace ")
        and "{" in stripped
        and stripped.endswith("}")
        and content_pattern("cpp.predicate.e44f15dab14a71e7").search(stripped)
        and any(signal in stripped for signal in (",", "=", "::", "<"))
    )


def is_model_owned_span(span: Any, eligible_span_ids: Collection[str] | None) -> bool:
    """Return whether authenticated selection permits the model to author ``span``."""

    return (
        eligible_span_ids is not None
        and getattr(span, "kind", None) == "prose"
        and getattr(span, "editable", getattr(span, "kind", None) == "prose") is True
        and getattr(span, "span_id", None) in eligible_span_ids
    )


def _required_narrative_spans(document: Any) -> tuple[Any, ...]:
    """Select model-owned parts using the pinned catalog's unit policy."""
    from ..classification.catalog import active_catalog
    from ..classification.authoring_units import authoring_units, part_authority

    catalog = active_catalog()
    selected = part_authority(authoring_units(document)) if catalog.authoring else None

    # The parser is the primary ownership authority.  A separately implemented
    # verifier check turns any parser disagreement into a hard packet-preflight
    # failure; model work never becomes the fallback classifier.
    from ..verification.text_signatures import _is_flattened_functional_code

    document_lines = document.text.split("\n")
    required: list[Any] = []
    for span in document.prose_spans:
        # The parser already validates and owns this 1-based location.
        line_number = span.line_index - 1
        line_text = ""
        if 0 <= line_number < len(document_lines):
            line_text = document_lines[line_number].rstrip("\r")
        if (
            _is_flattened_functional_code(line_text)
            or _is_flattened_functional_code(span.text)
            or _looks_like_functional_assignment_text(span.text)
        ):
            raise PipelineError(
                "parser exposed functional syntax as author prose: "
                + span_source_ref(document.rel, span.line_index, span.span_id)
            )
        if selected is not None:
            if span.span_id in selected:
                required.append(span)
            continue
        text = span.text.strip()
        words = content_pattern("cpp.predicate.a09129490a20d53b").findall(span.text)
        if len(words) < 2:
            continue
        if content_pattern("cpp.predicate.87970f2482e26fde").fullmatch(text):
            continue
        line_start = document.text.rfind("\n", 0, span.start) + 1
        line_end = document.text.find("\n", span.end)
        if line_end < 0:
            line_end = len(document.text)
        line = document.text[line_start:line_end].lstrip(" \t>")
        if content_pattern("cpp.predicate.75c55df81ec90055").match(line):
            continue
        required.append(span)
    required_ids = frozenset(span.span_id for span in required)
    return tuple(
        span for span in required if is_model_owned_span(span, required_ids)
    )


__all__ = ["is_model_owned_span"]
