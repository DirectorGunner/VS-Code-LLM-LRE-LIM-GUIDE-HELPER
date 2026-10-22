"""Coerce a verification policy and decode one exact patch submission into validated patches."""

from __future__ import annotations

import hashlib
import hmac
import json
import unicodedata
from collections.abc import Mapping
from collections.abc import Sequence
from typing import Any
from kaizen_components.paths import shown_error
from .unicode_tables import _SEMANTIC_RISK_GROUPS, _SEMANTIC_TERM_WORD_RE
from .verdicts import Finding, VerificationPolicy, _DuplicateJSONKey, _Patch, _finding


def parse_patch_json(payload: bytes | str) -> tuple[dict[str, str], ...]:
    """Parse exact untrusted patch JSON or raise ``ValueError``.

    This convenience function exposes the same strict schema used by
    :func:`verify_candidate` without rendering anything.
    """

    patches, _digest, findings = _parse_patch_input(payload)
    if findings:
        raise ValueError("; ".join(f"{item.code}: {item.message}" for item in findings))
    return tuple(
        {
            "span_id": item.span_id,
            "replacement_text": item.replacement_text,
        }
        for item in patches
    )


def _coerce_policy(
    policy: VerificationPolicy | Mapping[str, Any] | None,
) -> VerificationPolicy:
    if policy is None:
        return VerificationPolicy()
    if isinstance(policy, VerificationPolicy):
        return policy
    if not isinstance(policy, Mapping):
        raise TypeError("policy must be VerificationPolicy or a mapping")
    verifier_keys = {
        "verbatim_run_words",
        "repeat_word_run",
        "low_diversity_window",
        "low_diversity_max_unique_ratio",
        "low_diversity_min_dominant_ratio",
    }
    # The campaign policy contains orchestration and packaging fields as well
    # as verifier fields.  Accept that exact known envelope without letting an
    # unknown/typo key silently alter verification.
    campaign_keys = {
        "schema_version",
        "policy_id",
        "normal_reviews_required",
        "high_risk_reviews_required",
        "max_attempts",
        "root_expert_attempt_ordinal",
        "high_risk_traits",
        "semantic_risk_terms",
        "max_frontmatter_description_chars",
        "forbid_unicode_normalization",
        "candidate_structure_is_never_authoritative",
        "functional_path_patterns",
        "suspicious_literals",
        "mojibake_markers",
    }
    unknown = set(policy) - verifier_keys - campaign_keys
    if unknown:
        raise ValueError(f"unknown policy keys: {sorted(unknown)!r}")
    if "schema_version" in policy and (
        type(policy["schema_version"]) is not int
        or policy["schema_version"] != 1
    ):
        raise ValueError("unsupported campaign policy schema_version")
    if "policy_id" in policy and (
        type(policy["policy_id"]) is not str
        or policy["policy_id"] != "reprose-source-owned"
    ):
        raise ValueError("unsupported campaign policy_id")
    exact_integer_fields = {
        "normal_reviews_required": 1,
        "high_risk_reviews_required": 2,
        "root_expert_attempt_ordinal": 4,
    }
    for key, expected in exact_integer_fields.items():
        if key in policy and (
            type(policy[key]) is not int or policy[key] != expected
        ):
            raise ValueError(f"{key} must be the integer {expected}")
    if "max_attempts" in policy and (
        type(policy["max_attempts"]) is not int
        or policy["max_attempts"] != 3
    ):
        raise ValueError("max_attempts must be the integer 3")
    if "max_frontmatter_description_chars" in policy and (
        type(policy["max_frontmatter_description_chars"]) is not int
        or policy["max_frontmatter_description_chars"] < 1
    ):
        raise ValueError(
            "max_frontmatter_description_chars must be a positive integer"
        )
    if "high_risk_traits" in policy:
        traits = policy["high_risk_traits"]
        if (
            type(traits) is not list
            or any(type(item) is not str for item in traits)
            or tuple(traits)
            != ("new", "former-full", "retried", "anomalous", "heavy")
        ):
            raise ValueError(
                "high_risk_traits must be the exact ordered approved trait enum list"
            )
    if "semantic_risk_terms" in policy:
        _validate_semantic_risk_terms(policy["semantic_risk_terms"])
    if "forbid_unicode_normalization" in policy and (
        type(policy["forbid_unicode_normalization"]) is not bool
        or policy["forbid_unicode_normalization"] is not True
    ):
        raise ValueError("campaign policy must forbid Unicode normalization")
    if "candidate_structure_is_never_authoritative" in policy and (
        type(policy["candidate_structure_is_never_authoritative"]) is not bool
        or policy["candidate_structure_is_never_authoritative"] is not True
    ):
        raise ValueError("candidate Markdown structure may never be authoritative")
    for key in (
        "functional_path_patterns",
        "suspicious_literals",
        "mojibake_markers",
    ):
        if key in policy and (
            type(policy[key]) is not list
            or (not policy[key] and key != "functional_path_patterns")
            or any(type(item) is not str or not item for item in policy[key])
            or len(policy[key]) != len(set(policy[key]))
        ):
            qualifier = "" if key == "functional_path_patterns" else "nonempty "
            raise ValueError(f"{key} must be a {qualifier}unique string list")
    selected = {key: policy[key] for key in verifier_keys if key in policy}
    for key in (
        "functional_path_patterns",
        "suspicious_literals",
        "mojibake_markers",
    ):
        if key in policy:
            selected[key] = tuple(policy[key])
    return VerificationPolicy(**selected)


def _validate_semantic_risk_terms(value: Any) -> None:
    if not isinstance(value, Mapping) or set(value) != _SEMANTIC_RISK_GROUPS:
        raise ValueError(
            "semantic_risk_terms must contain the exact approved term groups"
        )
    for group in sorted(_SEMANTIC_RISK_GROUPS):
        terms = value[group]
        if (
            type(terms) is not list
            or not terms
            or any(type(term) is not str for term in terms)
            or len(terms) != len(set(terms))
        ):
            raise ValueError(
                f"semantic_risk_terms[{group!r}] must be a nonempty unique string list"
            )
        for term in terms:
            words = term.split(" ")
            if (
                term != term.strip()
                or term != term.casefold()
                or unicodedata.normalize("NFC", term) != term
                or any(_SEMANTIC_TERM_WORD_RE.fullmatch(word) is None for word in words)
            ):
                raise ValueError(
                    f"semantic_risk_terms[{group!r}] contains an invalid normalized term"
                )


def _select_expected_hash(
    source_sha256: str | None,
    expected_source_sha256: str | None,
    blocking: list[Finding],
) -> str | None:
    if source_sha256 is not None and expected_source_sha256 is not None:
        if (
            type(source_sha256) is not str
            or type(expected_source_sha256) is not str
            or not hmac.compare_digest(source_sha256, expected_source_sha256)
        ):
            blocking.append(
                _finding(
                    "SRC",
                    "SRC_HASH_BINDING_CONFLICT",
                    "Conflicting expected source hashes were supplied.",
                    source_sha256=source_sha256,
                    expected_source_sha256=expected_source_sha256,
                )
            )
        return source_sha256
    return source_sha256 if source_sha256 is not None else expected_source_sha256


def _parse_patch_input(
    patches: Sequence[Mapping[str, Any]] | bytes | str,
) -> tuple[list[_Patch], str | None, list[Finding]]:
    findings: list[Finding] = []
    value: Any = patches

    if type(patches) is bytes:
        try:
            text = patches.decode("utf-8", errors="strict")
        except UnicodeDecodeError as exc:
            findings.append(
                _finding(
                    "ENC",
                    "ENC_CANDIDATE_UTF8",
                    "Candidate patch JSON is not strict UTF-8.",
                    start=exc.start,
                    end=exc.end,
                    reason=exc.reason,
                )
            )
            return [], None, findings
        value, json_findings = _decode_patch_json(text)
        findings.extend(json_findings)
    elif type(patches) is str:
        try:
            patches.encode("utf-8", errors="strict")
        except UnicodeEncodeError as exc:
            findings.append(
                _finding(
                    "ENC",
                    "ENC_CANDIDATE_UTF8",
                    "Candidate patch JSON contains a Unicode surrogate.",
                    start=exc.start,
                    end=exc.end,
                )
            )
            return [], None, findings
        value, json_findings = _decode_patch_json(patches)
        findings.extend(json_findings)

    normalized: list[_Patch] = []
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        for index, item in enumerate(value):
            if type(item) is not dict:
                findings.append(
                    _finding(
                        "ORG",
                        "ORG_PATCH_SCHEMA",
                        "Each patch must be an object with exactly span_id and replacement_text.",
                        index=index,
                        actual_type=type(item).__name__,
                    )
                )
                continue
            keys = list(item.keys())
            if len(keys) != 2 or set(keys) != {"span_id", "replacement_text"}:
                findings.append(
                    _finding(
                        "ORG",
                        "ORG_PATCH_SCHEMA",
                        "Each patch must have exactly the span_id and replacement_text keys.",
                        index=index,
                        keys=[str(key) for key in keys],
                    )
                )
                continue
            span_id = item["span_id"]
            replacement_text = item["replacement_text"]
            if (
                type(span_id) is not str
                or not span_id
                or type(replacement_text) is not str
            ):
                findings.append(
                    _finding(
                        "ORG",
                        "ORG_PATCH_SCHEMA",
                        "span_id must be non-empty and replacement_text must be a string.",
                        index=index,
                        span_id_type=type(span_id).__name__,
                        replacement_text_type=type(replacement_text).__name__,
                    )
                )
                continue
            normalized.append(_Patch(span_id, replacement_text))
    else:
        findings.append(
            _finding(
                "ORG",
                "ORG_PATCH_SCHEMA",
                "Patches must be an exact ordered replacement_text array.",
                actual_type=type(value).__name__,
            )
        )

    candidate_sha256: str | None = None
    if not findings:
        canonical = [
            {
                "span_id": item.span_id,
                "replacement_text": item.replacement_text,
            }
            for item in normalized
        ]
        canonical_raw = json.dumps(
            canonical,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
        candidate_sha256 = hashlib.sha256(canonical_raw).hexdigest()
    return normalized, candidate_sha256, findings


def _decode_patch_json(text: str) -> tuple[Any, list[Finding]]:
    def object_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise _DuplicateJSONKey(key)
            result[key] = value
        return result

    def reject_constant(value: str) -> Any:
        raise ValueError(f"non-standard JSON constant {value}")

    try:
        value = json.loads(
            text,
            object_pairs_hook=object_pairs,
            parse_constant=reject_constant,
        )
    except (_DuplicateJSONKey, ValueError, json.JSONDecodeError) as exc:
        return None, [
            _finding(
                "ORG",
                "ORG_PATCH_JSON",
                "Candidate patch payload is not exact JSON.",
                error=shown_error(exc),
            )
        ]
    if not isinstance(value, list):
        return None, [
            _finding(
                "ORG",
                "ORG_PATCH_SCHEMA",
                "Untrusted candidate JSON must be a top-level patch array.",
                actual_type=type(value).__name__,
            )
        ]
    return value, []
