"""Optional llama.cpp filename-purpose label review."""

from __future__ import annotations

import hashlib
import json
import re
import tomllib
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import urlparse

from ..code_line_audit_scan import AuditedFile, AuditError
from ..db import read_retry
from .checks import AuditFinding, make_finding
from .source_projection import PROJECTION_VERSION, strip_comments


REVIEW_CONTRACT_VERSION = "filename-purpose-label-v1"
RESPONSE_ATTEMPTS = 3
_ARC_FILE = Path("docs") / "ARCHITECTURE_main.html"
_ARC_060 = re.compile(r'<li id="ARC-060">(?P<body>.*?)</li>', re.DOTALL)
_NAME_LIMITS = re.compile(
    r"A code file name and a directory name SHOULD stay at or below (?P<should>\d+) "
    r"characters and MUST stay at or below (?P<must>\d+) characters"
)
_STOP_WORDS = frozenset({
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "in", "into",
    "is", "it", "of", "on", "or", "that", "the", "this", "to", "with", "without",
})


@dataclass(frozen=True)
class ReviewConfiguration:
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
    model_id: str | None


def _advisory(
    finding_type: str,
    path: str,
    observed: str,
    message: str,
    content_identity: str,
) -> AuditFinding:
    return make_finding(
        finding_type, "ARC-048", "SHOULD", path, None, observed, None, message,
        content_identity,
    )


def _regular_bytes(path: Path, *, label: str, maximum: int) -> bytes:
    if path.is_symlink() or bool(getattr(path, "is_junction", lambda: False)()):
        raise AuditError(f"{label} must be a regular non-link file")
    try:
        stat = path.stat()
        raw = path.read_bytes()
    except OSError as error:
        raise AuditError(f"{label} is unavailable: {error}") from error
    if not path.is_file() or stat.st_size > maximum:
        raise AuditError(f"{label} must be a regular file no larger than {maximum} bytes")
    return raw


def _arc_name_limits(workspace: Path) -> tuple[int, int]:
    raw = _regular_bytes(
        workspace / _ARC_FILE,
        label=_ARC_FILE.as_posix(),
        maximum=2_000_000,
    )
    try:
        architecture = raw.decode("utf-8")
    except UnicodeError as error:
        raise AuditError(f"{_ARC_FILE.as_posix()} is not valid UTF-8") from error
    matches = tuple(_ARC_060.finditer(architecture))
    if len(matches) != 1:
        raise AuditError("docs/ARCHITECTURE_main.html must contain exactly one ARC-060 rule")
    limits = _NAME_LIMITS.search(matches[0].group("body"))
    if limits is None:
        raise AuditError("ARC-060 filename SHOULD and MUST character limits could not be parsed")
    should = int(limits.group("should"))
    must = int(limits.group("must"))
    if should < 1 or must < should:
        raise AuditError("ARC-060 filename character limits are invalid")
    return should, must


def _review_contract_sha256(prompt: str, *, name_should: int, name_must: int) -> str:
    material = json.dumps(
        {
            "contract": REVIEW_CONTRACT_VERSION,
            "projection": PROJECTION_VERSION,
            "prompt": prompt,
            "name_should": name_should,
            "name_must": name_must,
            "response_attempts": RESPONSE_ATTEMPTS,
            "stop_words": sorted(_STOP_WORDS),
        },
        ensure_ascii=True,
        separators=(",", ":"),
        sort_keys=True,
    )
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def _configuration(workspace: Path) -> ReviewConfiguration:
    path = workspace / "configuration.toml"
    raw = _regular_bytes(path, label="configuration.toml", maximum=65_536)
    try:
        parsed = tomllib.loads(raw.decode("utf-8"))
    except (UnicodeError, tomllib.TOMLDecodeError) as error:
        raise AuditError(f"configuration.toml is invalid UTF-8 TOML: {error}") from error
    if parsed.get("schema_version") != 1:
        raise AuditError("configuration.toml schema_version must be exactly 1")
    code_audit = parsed.get("code_audit", {})
    if not isinstance(code_audit, dict) or set(code_audit) - {"filename_review"}:
        raise AuditError("configuration.toml [code_audit] contains unknown reviewer-lane keys")
    lane = code_audit.get("filename_review", {})
    allowed = {"runtime", "model", "filename_gen_prompt"}
    if not isinstance(lane, dict) or set(lane) - allowed:
        raise AuditError("configuration.toml [code_audit.filename_review] contains unknown keys")
    if lane.get("runtime") != "llama.cpp":
        raise AuditError("configuration.toml filename reviewer runtime must be llama.cpp")
    model = lane.get("model")
    if model is not None and (not isinstance(model, str) or not model.strip()):
        raise AuditError("configuration.toml filename reviewer model must be a nonempty string")
    prompt = lane.get("filename_gen_prompt")
    if not isinstance(prompt, str) or not prompt.strip():
        raise AuditError("configuration.toml filename_gen_prompt must be a nonempty string")
    if prompt.count("<source>") != 1:
        raise AuditError("configuration.toml filename_gen_prompt must contain <source> exactly once")
    if "{arc_060_should}" not in prompt:
        raise AuditError(
            "configuration.toml filename_gen_prompt must contain {arc_060_should}"
        )
    name_should, name_must = _arc_name_limits(workspace)
    return ReviewConfiguration(
        model_id=None if model is None else model.strip(),
        prompt_template=prompt,
        name_should=name_should,
        name_must=name_must,
        configuration_sha256=hashlib.sha256(raw).hexdigest(),
        review_contract_sha256=_review_contract_sha256(
            prompt,
            name_should=name_should,
            name_must=name_must,
        ),
    )


def _active_profile(devroot: Path) -> tuple[str, dict[str, Any]]:
    path = devroot / "llama.cpp" / "active.json"
    try:
        raw = path.read_bytes()
        profile = json.loads(raw.decode("utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise RuntimeError(f"llama.cpp active profile is unavailable: {error}") from error
    if (
        not isinstance(profile, dict)
        or profile.get("runtime") != "llama.cpp"
        or profile.get("active") is not True
    ):
        raise RuntimeError("llama.cpp active profile is not an active llama.cpp selection")
    base_url = str(profile.get("base_url") or "").rstrip("/")
    parsed = urlparse(base_url)
    if parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}:
        raise RuntimeError("llama.cpp active profile base_url must be loopback HTTP")
    return base_url, profile


def _request_json(url: str, *, payload: dict[str, object] | None, timeout: float) -> Any:
    body = None if payload is None else json.dumps(payload, ensure_ascii=True).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=body,
        headers={"Accept": "application/json", "Content-Type": "application/json"},
        method="GET" if payload is None else "POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def _advertised_models(base_url: str) -> set[str]:
    payload = _request_json(base_url + "/models", payload=None, timeout=2.0)
    rows = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        raise RuntimeError("llama.cpp /models response is incompatible")
    return {
        str(row["id"])
        for row in rows
        if isinstance(row, dict) and isinstance(row.get("id"), str)
    }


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
        raise ValueError("llama.cpp response has no assistant text content") from error
    if not isinstance(content, str):
        raise ValueError("llama.cpp assistant content is not text")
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
        .replace("{arc_060_should}", str(configuration.name_should))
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
        payload = _request_json(
            base_url + "/chat/completions",
            payload=request,
            timeout=60.0,
        )
        try:
            label, words = _validate_label(_response_text(payload), maximum=maximum)
        except ValueError as error:
            last_error = str(error)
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
) -> ReviewerResult:
    """Review changed filenames sequentially without affecting deterministic findings."""

    configuration = _configuration(workspace)
    model_id = configuration.model_id
    if model_id is None:
        finding = _advisory(
            "reviewer-unconfigured", ".", "model-missing",
            "llama.cpp filename review is unconfigured; set the exact advertised model id",
            configuration.configuration_sha256,
        )
        return ReviewerResult((finding,), (), "unconfigured", None)
    try:
        base_url, _profile = _active_profile(devroot)
        if model_id not in _advertised_models(base_url):
            raise RuntimeError(f"configured model {model_id!r} is not advertised by the selected server")
    except Exception as error:
        finding = _advisory(
            "reviewer-unavailable", ".", "runtime-unavailable",
            f"llama.cpp filename review is unavailable: {error}",
            configuration.configuration_sha256,
        )
        return ReviewerResult((finding,), (), "unavailable", model_id)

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
                reason = f"filename source projection failed: {error}"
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
                            f"llama.cpp filename review stopped after transport failure: HTTP {error.code}",
                            configuration.configuration_sha256,
                        )
                        findings.append(unavailable)
                        break
                    label = proposed = ""
                    verdict = "uncertain"
                    attempts = 1
                    reason = f"complete-file review refused by llama.cpp with HTTP {error.code}"
                except (OSError, UnicodeError, ValueError, json.JSONDecodeError) as error:
                    unavailable = _advisory(
                        "reviewer-unavailable", ".", "transport-or-response-failed",
                        f"llama.cpp filename review stopped: {error}",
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
    return ReviewerResult(tuple(findings), tuple(cache_rows), "configured", model_id)


__all__ = [
    "RESPONSE_ATTEMPTS",
    "REVIEW_CONTRACT_VERSION",
    "ReviewConfiguration",
    "ReviewerResult",
    "review_names",
]
