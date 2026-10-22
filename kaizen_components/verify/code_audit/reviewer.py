"""Optional filename-purpose label review through a chat model served by the selected runtime."""

from __future__ import annotations

from kaizen_components.json_text import json_text
from kaizen_components import message_display as display

from kaizen_components.language_text import word
from kaizen_components.paths import shown_error
import hashlib
import json
import re
import urllib.error
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from kaizen_components.verify.code_line_audit_scan import AuditedFile
from kaizen_components.verify.code_line_audit_scan import AuditError
from kaizen_components.verify.code_line_audit_scan import AuditLimits
from kaizen_components.db import read_retry
from kaizen_components.model_availability import (
    IN_PROCESS_RUNTIME_ID,
    RUNTIME_IDS,
    SERVED_RUNTIME_IDS,
    loopback_base_url,
    request_json,
    served_models,
)
from kaizen_components.verify.code_audit.checks import AuditFinding
from kaizen_components.verify.code_audit.checks import make_finding
from kaizen_components.verify.code_audit.source_projection import PROJECTION_VERSION
from kaizen_components.verify.code_audit.source_projection import strip_comments


REVIEW_CONTRACT_VERSION = "filename-purpose-label-v1"
# The reviewer lane's own refusal. A code-vector model selection and this lane answer to different
# operators, so a wrong [code_audit.filename_review] must not read as a wrong [code_vectors].
CONFIGURATION_DENIAL = "DENIED_CODE_AUDIT_REVIEW_CONFIGURATION"
RESPONSE_ATTEMPTS = 3
_STOP_WORDS = frozenset({
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "in", "into",
    "is", "it", "of", "on", "or", "that", "the", "this", "to", "with", "without",
})


@dataclass(frozen=True)
class ReviewConfiguration:
    runtime: str
    base_url: str | None
    model_id: str | None
    prompt_template: str
    name_should: int
    name_must: int
    configuration_sha256: str
    review_contract_sha256: str


@dataclass(frozen=True)
class ReviewerResult:
    findings: tuple[AuditFinding, ...]
    cache_rows: tuple[
        tuple[str, str, str, str, str, str, str, str, int, str],
        ...,
    ]
    state: str
    runtime: str
    model_id: str | None


def _advisory(
    finding_type: str,
    path: str,
    observed: str,
    message: str,
    content_identity: str,
) -> AuditFinding:
    return make_finding(
        finding_type, "SHOULD", path, None, observed, None, message,
        content_identity,
    )


def _review_contract_sha256(prompt: str, *, runtime: str, name_should: int, name_must: int) -> str:
    material = json_text({
            "contract": REVIEW_CONTRACT_VERSION,
            "projection": PROJECTION_VERSION,
            "runtime": runtime,
            "prompt": prompt,
            "name_should": name_should,
            "name_must": name_must,
            "response_attempts": RESPONSE_ATTEMPTS,
            "stop_words": sorted(_STOP_WORDS),
        }, separators=(",", ":"), sort_keys=True)
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def _lane_refusal(message: str | display.Message) -> AuditError:
    """Preserve canonical lane errors while accepting explicit owned display recipes."""

    canonical = message.canonical if isinstance(message, display.Message) else message
    error = AuditError(
        canonical,
        required_action=word('operation.verify.audit.reviewer_declaration'),
        code=CONFIGURATION_DENIAL,
    )
    return display.attach(error, message) if isinstance(message, display.Message) else error


def _base_url(runtime: str, declared: object) -> str | None:
    """The loopback base URL a served lane declares, or None for the runtime's own address."""

    if declared is None:
        return None
    if runtime == "llama_cpp":
        raise _lane_refusal(
            display.text('core.verify.reviewer_errors.url.profile')
        )
    base_url = loopback_base_url(declared)
    if base_url is None:
        raise _lane_refusal(
            display.text('core.verify.reviewer_errors.url.loopback'))
    return base_url


def _configuration(*, limits: AuditLimits) -> ReviewConfiguration:
    """Validate the reviewer lane in the one configuration document.

    The file is read and parsed by ``configuration_settings``; the checks below are this lane's
    own, and they refuse with the reviewer's code so an audit operator is not sent to fix code vectors.
    """

    from kaizen_components.configuration_settings import document

    read = document()
    raw, parsed = read.raw, read.parsed
    if not parsed:
        raise _lane_refusal(display.text('core.verify.reviewer_errors.configuration.empty'))
    if parsed.get("schema_version") != 1:
        raise _lane_refusal(display.text('core.verify.reviewer_errors.configuration.version'))
    code_audit = parsed.get("code_audit", {})
    if not isinstance(code_audit, dict) or set(code_audit) - {"filename_review"}:
        raise _lane_refusal(display.text('core.verify.reviewer_errors.configuration.audit_keys'))
    lane = code_audit.get("filename_review", {})
    allowed = {"runtime", "base_url", "model", "filename_gen_prompt"}
    if not isinstance(lane, dict) or set(lane) - allowed:
        raise _lane_refusal(display.text('core.verify.reviewer_errors.configuration.review_keys'))
    runtime = lane.get("runtime")
    if runtime not in RUNTIME_IDS:
        raise _lane_refusal(
            display.text('core.verify.reviewer_errors.runtime.allowed', runtimes=", ".join(RUNTIME_IDS))
        )
    if runtime == IN_PROCESS_RUNTIME_ID:
        message = display.text('core.verify.reviewer_errors.runtime.process', runtime=display.capture(runtime))
        raise display.attach(AuditError(
            message.canonical,
            required_action=(
                word('operation.verify.audit.served_runtime', runtimes=", ".join(SERVED_RUNTIME_IDS))
            ),
            code=CONFIGURATION_DENIAL,
        ), message)
    base_url = _base_url(runtime, lane.get("base_url"))
    model = lane.get("model")
    if model is not None and (not isinstance(model, str) or not model.strip()):
        raise _lane_refusal(display.text('core.verify.reviewer_errors.model.string'))
    prompt = lane.get("filename_gen_prompt")
    if not isinstance(prompt, str) or not prompt.strip():
        raise _lane_refusal(display.text('core.verify.reviewer_errors.prompt.string'))
    if prompt.count("<source>") != 1:
        raise _lane_refusal(
            display.text('core.verify.reviewer_errors.prompt.source'))
    if "{code_path_name_target_code_points}" not in prompt:
        raise _lane_refusal(
            display.text('core.verify.reviewer_errors.prompt.limit', prompt_field='{code_path_name_target_code_points}')
        )
    name_should = limits.target_name_code_points
    name_must = limits.maximum_name_code_points
    return ReviewConfiguration(
        runtime=runtime,
        base_url=base_url,
        model_id=None if model is None else model.strip(),
        prompt_template=prompt,
        name_should=name_should,
        name_must=name_must,
        configuration_sha256=hashlib.sha256(raw).hexdigest(),
        review_contract_sha256=_review_contract_sha256(
            prompt,
            runtime=runtime,
            name_should=name_should,
            name_must=name_must,
        ),
    )


def _cached(
    path: str,
    content_sha256: str,
    model_id: str,
    review_contract_sha256: str,
) -> tuple[str, str, str, str, int] | None:
    def operation(conn: Any) -> tuple[str, str, str, str, int] | None:
        row = conn.execute(
            "SELECT purpose_label,proposed_filename,filename_verdict,bounded_reason,attempt_count "
            "FROM verification_code_filename_reviews "
            "WHERE path=? AND content_sha256=? AND model_id=? AND review_contract_sha256=?",
            (path, content_sha256, model_id, review_contract_sha256),
        ).fetchone()
        return None if row is None else (
            str(row[0]),
            str(row[1]),
            str(row[2]),
            str(row[3]),
            int(row[4]),
        )

    return read_retry(operation)


def _response_text(payload: Any) -> str:
    try:
        content = payload["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as error:
        raise ValueError("the chat response has no assistant text content") from error
    if not isinstance(content, str):
        raise ValueError("the chat assistant content is not text")
    return content


def _validate_label(content: str, *, maximum: int) -> tuple[str, tuple[str, ...]]:
    label = content.strip()
    if not label:
        raise ValueError("purpose label is empty")
    if "\r" in label or "\n" in label:
        raise ValueError("purpose label is not a single line")
    if len(label) > maximum:
        raise ValueError(f"purpose label exceeds {maximum} characters")
    words = tuple(label.split(" "))
    if len(words) not in {2, 3} or any(not word for word in words):
        raise ValueError("purpose label must contain exactly 2 or 3 single-spaced words")
    if any(not word.isalpha() for word in words):
        raise ValueError("purpose label words must contain letters only")
    if any(word.casefold() in _STOP_WORDS for word in words):
        raise ValueError("purpose label contains a stop word")
    return label, words


def _render_prompt(configuration: ReviewConfiguration, source: str) -> str:
    return (
        configuration.prompt_template
        .replace("{code_path_name_target_code_points}", str(configuration.name_should))
        .replace("<source>", source)
    )


def _filename_words(path: Path) -> tuple[str, ...]:
    stem = path.name[:-len(path.suffix)] if path.suffix else path.name
    stem = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", stem)
    stem = re.sub(r"(?<=[A-Z])(?=[A-Z][a-z])", " ", stem)
    return tuple(
        token.casefold()
        for token in re.findall(r"[^\W_]+", stem.replace("-", " "), re.UNICODE)
    )


def _transform_label(
    label: str,
    words: tuple[str, ...],
    path: Path,
) -> tuple[str, str, str]:
    proposed = "_".join(word.casefold() for word in words) + path.suffix.casefold()
    aligned = _filename_words(path) == tuple(word.casefold() for word in words)
    if aligned:
        return proposed, "aligned", f"validated purpose label {label!r} matches {path.name!r}"
    return (
        proposed,
        "mismatch",
        f"validated purpose label {label!r} maps to {proposed!r}, not {path.name!r}",
    )


def _generate_label(
    base_url: str,
    *,
    request: dict[str, object],
    maximum: int,
) -> tuple[str | None, tuple[str, ...], int, str]:
    last_error = "purpose label validation failed"
    for attempt in range(1, RESPONSE_ATTEMPTS + 1):
        payload = request_json(
            base_url + "/chat/completions",
            payload=request,
            timeout=60.0,
        )
        try:
            label, words = _validate_label(_response_text(payload), maximum=maximum)
        except ValueError as error:
            last_error = shown_error(error)
            continue
        return label, words, attempt, ""
    return None, (), RESPONSE_ATTEMPTS, (
        f"filename model returned no valid purpose label after {RESPONSE_ATTEMPTS} "
        f"identical attempts: {last_error}"
    )


def review_names(
    records: Iterable[AuditedFile],
    *,
    workspace: Path,
    devroot: Path,
    limits: AuditLimits,
) -> ReviewerResult:
    """Review changed filenames sequentially without affecting deterministic findings."""

    configuration = _configuration(limits=limits)
    runtime = configuration.runtime
    model_id = configuration.model_id
    if model_id is None:
        finding = _advisory(
            "reviewer-unconfigured", ".", "model-missing",
            f"{runtime} filename review is unconfigured; set the exact model id the {runtime} server advertises",
            configuration.configuration_sha256,
        )
        return ReviewerResult((finding,), (), "unconfigured", runtime, None)
    try:
        base_url, advertised = served_models(
            runtime, devroot=devroot, base_url=configuration.base_url,
        )
        if model_id not in advertised:
            raise RuntimeError(
                f"configured model {model_id!r} is not advertised by the {runtime} server")
    except Exception as error:
        finding = _advisory(
            "reviewer-unavailable", ".", "runtime-unavailable",
            f"{runtime} filename review is unavailable: {shown_error(error)}",
            configuration.configuration_sha256,
        )
        return ReviewerResult((finding,), (), "unavailable", runtime, model_id)

    findings: list[AuditFinding] = []
    cache_rows: list[tuple[str, str, str, str, str, str, str, str, int, str]] = []
    reviewed_at = datetime.now(timezone.utc).isoformat()
    for record in records:
        path = record.absolute_path.relative_to(workspace).as_posix()
        cached = _cached(
            path,
            record.content_sha256,
            model_id,
            configuration.review_contract_sha256,
        )
        if cached is not None:
            label, proposed, verdict, reason, attempts = cached
        else:
            try:
                source = record.absolute_path.read_text(encoding="utf-8")
                projected = strip_comments(source, record.absolute_path)
            except (OSError, UnicodeError, ValueError) as error:
                label = proposed = ""
                verdict = "uncertain"
                attempts = 0
                reason = f"filename source projection failed: {shown_error(error)}"
            else:
                request = {
                    "model": model_id,
                    "temperature": 0,
                    "max_tokens": 48,
                    "messages": [{
                        "role": "user",
                        "content": _render_prompt(configuration, projected),
                    }],
                }
                try:
                    generated, words, attempts, reason = _generate_label(
                        base_url,
                        request=request,
                        maximum=configuration.name_should,
                    )
                    if generated is None:
                        label = proposed = ""
                        verdict = "uncertain"
                    else:
                        label = generated
                        proposed, verdict, reason = _transform_label(
                            label,
                            words,
                            record.absolute_path,
                        )
                except urllib.error.HTTPError as error:
                    if error.code not in {400, 413, 422, 429, 503}:
                        unavailable = _advisory(
                            "reviewer-unavailable", ".", "transport-failed",
                            f"{runtime} filename review stopped after transport failure: HTTP {error.code}",
                            configuration.configuration_sha256,
                        )
                        findings.append(unavailable)
                        break
                    label = proposed = ""
                    verdict = "uncertain"
                    attempts = 1
                    reason = f"complete-file review refused by {runtime} with HTTP {error.code}"
                except (OSError, UnicodeError, ValueError, json.JSONDecodeError) as error:
                    unavailable = _advisory(
                        "reviewer-unavailable", ".", "transport-or-response-failed",
                        f"{runtime} filename review stopped: {shown_error(error)}",
                        configuration.configuration_sha256,
                    )
                    findings.append(unavailable)
                    break
            cache_rows.append((
                path,
                record.content_sha256,
                model_id,
                configuration.review_contract_sha256,
                label,
                proposed,
                verdict,
                reason[:1000],
                attempts,
                reviewed_at,
            ))
        if verdict in {"mismatch", "uncertain"}:
            findings.append(_advisory(
                "filename-purpose",
                path,
                label if label else verdict,
                reason,
                record.content_sha256,
            ))
    return ReviewerResult(tuple(findings), tuple(cache_rows), "configured", runtime, model_id)


__all__ = [
    "RESPONSE_ATTEMPTS",
    "REVIEW_CONTRACT_VERSION",
    "ReviewConfiguration",
    "ReviewerResult",
    "review_names",
]
