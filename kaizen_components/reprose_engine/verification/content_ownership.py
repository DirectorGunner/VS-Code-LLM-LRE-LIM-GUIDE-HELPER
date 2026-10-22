"""Authenticate template ownership independently of the supplied assignment object."""
from __future__ import annotations

from ..classification.catalog import active_catalog
from ..markdown.document_model import Document
from .verdicts import _finding


def content_ownership_findings(document, source_raw, rel, spans):
    from ..markdown.document_api import parse_document

    catalog = active_catalog()
    expected = parse_document(source_raw, rel, catalog=catalog)
    if not isinstance(document, Document):
        from ..classification.evidence import document_matches

        evidence = document_matches(expected, catalog)
        violations = [item.rule_id for item in evidence if any(
            span.kind == "prose" and span.start < item.end and span.end > item.start for span in spans
        )]
        if violations:
            return [_finding("SRC", "SRC_CONTENT_OWNERSHIP_MISMATCH",
                             "Supplied source ownership exposes protected template ranges.",
                             rule_ids=sorted(set(violations)))]
        return []
    actual_ranges = tuple((span.span_id, span.kind, span.start, span.end) for span in document.spans)
    expected_ranges = tuple((span.span_id, span.kind, span.start, span.end) for span in expected.spans)
    if document.content_catalog_sha256 != catalog.digest or actual_ranges != expected_ranges:
        return [_finding("SRC", "SRC_CONTENT_OWNERSHIP_MISMATCH",
                         "Source ownership does not match its pinned content catalog.",
                         expected_catalog_sha256=catalog.digest,
                         supplied_catalog_sha256=document.content_catalog_sha256)]
    return []
