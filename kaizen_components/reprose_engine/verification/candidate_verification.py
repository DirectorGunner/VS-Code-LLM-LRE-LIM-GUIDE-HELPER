"""Run every deterministic gate over one candidate rewrite and return its single verdict."""

from __future__ import annotations

import hashlib
import hmac
from collections.abc import Callable
from collections.abc import Mapping
from collections.abc import Sequence
from fnmatch import fnmatchcase
from types import MappingProxyType
from typing import Any
from kaizen_components.paths import shown_error
from kaizen_components.language_text import word
from .document_checks import (
    _valid_rel,
    _validate_document,
    _validate_required_span_ids,
)
from .publication_render import (
    _expected_render,
    _load_markdown_api,
    _publication_render,
    _render_bytes,
)
from .encoding_checks import _whole_document_encoding_findings
from .markdown_fidelity import (
    _malformed_markdown_fidelity_findings,
    _multiline_inline_fidelity_findings,
)
from .markdown_patterns import _HASH_RE
from .patch_identity import _patch_identity
from .policy_intake import _coerce_policy, _parse_patch_input, _select_expected_hash
from .prose_findings import _prose_findings
from .structure_checks import _structure_findings
from .unicode_security import _extract_fenced_blocks
from .verdicts import (
    Finding,
    VerificationPolicy,
    VerificationResult,
    _exact_text_equal,
    _exception_text,
    _finding,
    _make_result,
)


def verify_candidate(
    source_raw: bytes,
    rel: str,
    patches: Sequence[Mapping[str, Any]] | bytes | str,
    *,
    source_sha256: str | None = None,
    expected_source_sha256: str | None = None,
    required_span_ids: Sequence[str] | None = None,
    document: Any | None = None,
    parse_document: Callable[[bytes, str], Any] | None = None,
    render_document: Callable[[Any, Mapping[str, str]], bytes | str] | None = None,
    policy: VerificationPolicy | Mapping[str, Any] | None = None,
) -> VerificationResult:
    """Verify patches against pristine source bytes and source-defined spans.

    ``source_sha256`` is the assignment's expected source digest.  The
    ``expected_source_sha256`` spelling is accepted as an explicit alias; if
    both are supplied they must agree.  The actual raw-byte digest is always
    recomputed.  Parser and renderer callables can be injected for tests; when
    absent they are parsed lazily from the source bytes.
    """

    blocking: list[Finding] = []
    review: list[Finding] = []
    rendered_raw: bytes | None = None
    rendered_hash: str | None = None
    candidate_sha256: str | None = None
    patched_ids: tuple[str, ...] = ()
    changed_ids: tuple[str, ...] = ()

    try:
        effective_policy = _coerce_policy(policy)
    except (TypeError, ValueError) as exc:
        blocking.append(
            _finding("SRC", "SRC_POLICY_INVALID", "Verification policy is invalid.", error=shown_error(exc))
        )
        effective_policy = VerificationPolicy()

    if type(rel) is not str or not _valid_rel(rel):
        blocking.append(
            _finding(
                "SRC",
                "SRC_REL_INVALID",
                "rel must be a canonical relative POSIX path.",
                rel=rel if type(rel) is str else type(rel).__name__,
            )
        )

    if type(source_raw) is not bytes:
        blocking.append(
            _finding(
                "SRC",
                "SRC_BYTES_REQUIRED",
                "Pristine source must be supplied as bytes.",
                actual_type=type(source_raw).__name__,
            )
        )
        return _make_result(
            rel=rel if type(rel) is str else "",
            actual_source_hash=None,
            expected_source_hash=_select_expected_hash(
                source_sha256, expected_source_sha256, blocking
            ),
            candidate_sha256=None,
            rendered_raw=None,
            source_raw_for_change=None,
            blocking=blocking,
            review=review,
            changed_ids=(),
            patched_ids=(),
        )

    actual_source_hash = hashlib.sha256(source_raw).hexdigest()
    expected_hash = _select_expected_hash(
        source_sha256, expected_source_sha256, blocking
    )
    if expected_hash is None:
        blocking.append(
            _finding(
                "SRC",
                "SRC_HASH_REQUIRED",
                "An assignment-bound source SHA-256 is required.",
            )
        )
    elif type(expected_hash) is not str or not _HASH_RE.fullmatch(expected_hash):
        blocking.append(
            _finding(
                "SRC",
                "SRC_HASH_FORMAT",
                "Expected source SHA-256 must be 64 lowercase hexadecimal characters.",
                expected=expected_hash,
            )
        )
    elif not hmac.compare_digest(actual_source_hash, expected_hash):
        blocking.append(
            _finding(
                "SRC",
                "SRC_HASH_MISMATCH",
                "Pristine source bytes do not match the assignment-bound hash.",
                expected=expected_hash,
                actual=actual_source_hash,
            )
        )

    try:
        source_text = source_raw.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        blocking.append(
            _finding(
                "ENC",
                "ENC_SOURCE_UTF8",
                "Pristine source is not strict UTF-8.",
                start=exc.start,
                end=exc.end,
                reason=exc.reason,
            )
        )
        return _make_result(
            rel=rel,
            actual_source_hash=actual_source_hash,
            expected_source_hash=expected_hash,
            candidate_sha256=None,
            rendered_raw=None,
            source_raw_for_change=source_raw,
            blocking=blocking,
            review=review,
            changed_ids=(),
            patched_ids=(),
        )

    parsed_patches, candidate_sha256, schema_findings = _parse_patch_input(patches)
    blocking.extend(schema_findings)
    patched_ids = tuple(item.span_id for item in parsed_patches)

    if (document is None and parse_document is None) or render_document is None:
        try:
            loaded_parse, loaded_render = _load_markdown_api()
        except (ImportError, AttributeError) as exc:
            loaded_parse = None
            loaded_render = None
            blocking.append(
                _finding(
                    "SRC",
                    "SRC_MARKDOWN_API_UNAVAILABLE",
                    "The source-owned Markdown parser/renderer is unavailable.",
                    error=shown_error(exc),
                )
            )
        if parse_document is None:
            parse_document = loaded_parse
        if render_document is None:
            render_document = loaded_render

    if document is None and parse_document is not None:
        try:
            document = parse_document(source_raw, rel)
        except Exception as exc:  # parser failures are evidence, not crashes
            blocking.append(
                _finding(
                    "SRC",
                    "SRC_PARSE_FAILED",
                    "The source-owned Markdown parser failed.",
                    error=_exception_text(exc),
                )
            )

    if document is None:
        return _make_result(
            rel=rel,
            actual_source_hash=actual_source_hash,
            expected_source_hash=expected_hash,
            candidate_sha256=candidate_sha256,
            rendered_raw=None,
            source_raw_for_change=source_raw,
            blocking=blocking,
            review=review,
            changed_ids=(),
            patched_ids=patched_ids,
        )

    spans, offset_mode, document_text, document_prefix, document_findings = _validate_document(
        document, source_raw, source_text, rel
    )
    blocking.extend(document_findings)
    if not document_findings:
        from .content_ownership import content_ownership_findings

        try:
            blocking.extend(content_ownership_findings(document, source_raw, rel, spans))
        except ValueError as exc:
            blocking.append(_finding("SRC", "SRC_CLASSIFICATION_FAILED",
                                     "Source classification could not establish ownership.", error=shown_error(exc)))
    prose_spans = tuple(span for span in spans if span.kind == "prose")
    prose_by_id = {span.span_id: span for span in prose_spans}
    all_by_id = {span.span_id: span for span in spans}

    functional_rel = rel.casefold()
    from ..classification.ownership import preserved_file

    functional_path = preserved_file(rel) or any(
        fnmatchcase(functional_rel, pattern.casefold())
        for pattern in effective_policy.functional_path_patterns
    )
    if functional_path and prose_spans:
        blocking.append(
            _finding(
                "FID",
                "FID_FUNCTIONAL_PATH_PROSE",
                "A configured functional-data path must parse with zero editable prose.",
                rel=rel,
                prose_span_ids=[span.span_id for span in prose_spans],
            )
        )
    if functional_path and parsed_patches:
        blocking.append(
            _finding(
                "FID",
                "FID_FUNCTIONAL_PATH_PATCH",
                "A configured functional-data path accepts no candidate patches.",
                rel=rel,
                patched_span_ids=[item.span_id for item in parsed_patches],
            )
        )

    patch_map, identity_findings, identity_fatal = _patch_identity(
        parsed_patches, prose_spans, all_by_id, prose_by_id, schema_findings
    )
    blocking.extend(identity_findings)

    required, required_findings = _validate_required_span_ids(
        required_span_ids, prose_spans
    )
    blocking.extend(required_findings)
    if required_findings:
        identity_fatal = True
    if required is not None and tuple(item.span_id for item in parsed_patches) != required:
        actual_ids = tuple(item.span_id for item in parsed_patches)
        blocking.append(
            _finding(
                "ORG",
                "ORG_REQUIRED_SPAN_COVERAGE",
                "Author-job patches must exactly cover required spans in source order.",
                expected=list(required),
                actual=list(actual_ids),
                missing=[item for item in required if item not in actual_ids],
                unexpected=[item for item in actual_ids if item not in required],
            )
        )
        identity_fatal = True
    from .authoring_units import unit_change_authority

    allowed_unchanged, unit_findings = unit_change_authority(document, required, patch_map)
    blocking.extend(unit_findings)
    if required is not None:
        for span_id in required:
            if span_id not in patch_map:
                continue
            replacement = patch_map[span_id]
            if len(replacement) == 0 or not replacement.strip():
                blocking.append(
                    _finding(
                        "FID",
                        "FID_REQUIRED_PATCH_EMPTY",
                        "A required author-job prose patch may not be empty.",
                        span_id=span_id,
                    )
                )
            source_span = prose_by_id[span_id]
            if _exact_text_equal(replacement, source_span.text) and span_id not in allowed_unchanged:
                blocking.append(
                    _finding(
                        "FID",
                        "FID_REQUIRED_PATCH_NOOP",
                        "A required author-job prose patch must differ from source bytes.",
                        span_id=span_id,
                    )
                )

    changed_ids = tuple(
        span.span_id
        for span in prose_spans
        if span.span_id in patch_map
        and not _exact_text_equal(patch_map[span.span_id], span.text)
    )

    # Baseline rendering is an independent parser/renderer contract check.
    if render_document is None:
        blocking.append(
            _finding(
                "SRC",
                "SRC_RENDERER_UNAVAILABLE",
                "The source-owned Markdown renderer is unavailable.",
            )
        )
    else:
        try:
            baseline_raw = _render_bytes(render_document(document, {}))
            if baseline_raw != source_raw:
                blocking.append(
                    _finding(
                        "SRC",
                        "SRC_RENDER_BASELINE_MISMATCH",
                        "Parse-and-render with no patches did not reproduce source bytes.",
                        expected_sha256=actual_source_hash,
                        actual_sha256=hashlib.sha256(baseline_raw).hexdigest(),
                    )
                )
        except Exception as exc:
            blocking.append(
                _finding(
                    "SRC",
                    "SRC_RENDER_BASELINE_FAILED",
                    "Parse-and-render with no patches failed.",
                    error=_exception_text(exc),
                )
            )

        if not identity_fatal and offset_mode is not None:
            try:
                first = _render_bytes(render_document(document, patch_map))
                second = _render_bytes(render_document(document, patch_map))
                rendered_raw = first
                rendered_hash = hashlib.sha256(first).hexdigest()
                if first != second:
                    blocking.append(
                        _finding(
                            "SRC",
                            "SRC_RENDER_NONDETERMINISTIC",
                            "Rendering the same source-bound patches produced different bytes.",
                            first_sha256=rendered_hash,
                            second_sha256=hashlib.sha256(second).hexdigest(),
                        )
                    )
                expected_raw = _expected_render(
                    source_raw,
                    document_text,
                    document_prefix,
                    spans,
                    patch_map,
                    offset_mode,
                )
                if first != expected_raw:
                    blocking.append(
                        _finding(
                            "FID",
                            "FID_RENDER_OUTPUT_DRIFT",
                            "Renderer output differs from exact source-span substitution.",
                            expected_sha256=hashlib.sha256(expected_raw).hexdigest(),
                            actual_sha256=rendered_hash,
                        )
                    )
            except Exception as exc:
                blocking.append(
                    _finding(
                        "SRC",
                        "SRC_RENDER_FAILED",
                        "Rendering source-bound patches failed.",
                        error=_exception_text(exc),
                    )
                )

    from ..classification.ownership import source_view

    with source_view(rel=rel, document=document):
        prose_blocking, prose_review = _prose_findings(
            prose_spans, spans, patch_map, document_text, effective_policy, required,
        )
    blocking.extend(prose_blocking)
    review.extend(prose_review)

    if rendered_raw is not None:
        try:
            rendered_text = rendered_raw.decode("utf-8", errors="strict")
        except UnicodeDecodeError as exc:
            blocking.append(
                _finding(
                    "ENC",
                    "ENC_RENDERED_UTF8",
                    "Rendered candidate is not strict UTF-8.",
                    start=exc.start,
                    end=exc.end,
                    reason=exc.reason,
                )
            )
        else:
            blocking.extend(
                _whole_document_encoding_findings(
                    source_text, rendered_text, effective_policy
                )
            )
            source_markdown = source_text.removeprefix("\ufeff")
            rendered_markdown = rendered_text.removeprefix("\ufeff")
            blocking.extend(_structure_findings(source_markdown, rendered_markdown))
            if _extract_fenced_blocks(source_markdown) != _extract_fenced_blocks(rendered_markdown):
                blocking.append(
                    _finding(
                        "FID",
                        "FID_FENCED_CODE_DRIFT",
                        "Fenced code blocks are not byte-exact after rendering.",
                        source_blocks=len(_extract_fenced_blocks(source_markdown)),
                        rendered_blocks=len(_extract_fenced_blocks(rendered_markdown)),
                    )
                )
            blocking.extend(
                _multiline_inline_fidelity_findings(
                    source_markdown, rendered_markdown
                )
            )
            blocking.extend(
                _malformed_markdown_fidelity_findings(
                    source_markdown, rendered_markdown
                )
            )

    # Publication cleanup is an engine-owned byte transform, never a model
    # patch.  It runs only after the normal candidate has completed every
    # fidelity/originality/encoding/structure check above.
    prepublication_raw = rendered_raw
    rendered_raw, publication_findings = _publication_render(
        rel, source_raw, prepublication_raw
    )
    blocking.extend(publication_findings)
    rendered_hash = (
        hashlib.sha256(rendered_raw).hexdigest()
        if rendered_raw is not None
        else None
    )

    if changed_ids:
        review.append(
            Finding(
                category="SEM",
                code="SEM_REVIEW_REQUIRED",
                message=(
                    word('runtime.reprose_engine.answer.changed_prose_requires_independent')
                ),
                blocking=False,
                details=MappingProxyType({"span_ids": list(changed_ids)}),
            )
        )

    return _make_result(
        rel=rel,
        actual_source_hash=actual_source_hash,
        expected_source_hash=expected_hash,
        candidate_sha256=candidate_sha256,
        rendered_raw=rendered_raw,
        source_raw_for_change=source_raw,
        candidate_raw_for_change=prepublication_raw,
        rendered_hash=rendered_hash,
        blocking=blocking,
        review=review,
        changed_ids=changed_ids,
        patched_ids=patched_ids,
    )
