"""Apply source-view rules and explain the resulting complete ownership partition."""
from __future__ import annotations

from dataclasses import replace
from itertools import groupby

from .bounded_regex import ClassificationError
from .catalog import using_catalog
from .ownership import matching_rules, current_view
from .source_views import content_view, paragraph_views


def document_matches(document, catalog):
    matches = []
    lines = document.text.splitlines(keepends=True)
    offset = 0
    headings = {span.line_index: span.heading for span in document.spans}
    with using_catalog(catalog):
        for index, line in enumerate(lines, 1):
            body = line.rstrip("\r\n")
            context = {"rel": document.rel, "heading": headings.get(index),
                       "previous_line": lines[index - 2].rstrip("\r\n") if index > 1 else "",
                       "next_line": lines[index].rstrip("\r\n") if index < len(lines) else ""}
            value, positions = content_view(body, offset)
            for kind in ("line", "inline"):
                matches.extend(replace(item, start=positions[item.start], end=positions[item.end - 1] + 1)
                               for item in matching_rules(value, container=kind, **context) if item.end > item.start)
            offset += len(line)
        if any("paragraph" in rule.get("scope", {}).get("containers", ()) for rule in catalog.rules):
            for value, positions, line_index in paragraph_views(document):
                matches.extend(replace(item, start=positions[item.start], end=positions[item.end - 1] + 1)
                               for item in matching_rules(value, container="paragraph", rel=document.rel,
                                                          heading=headings.get(line_index)) if item.end > item.start)
        for (_, cell), grouped in groupby(document.spans, key=lambda span: (span.line_index, span.cell_index)):
            spans = list(grouped)
            if cell is None:
                continue
            start, end = spans[0].start, spans[-1].end
            matches.extend(replace(item, start=start + item.start, end=start + item.end)
                           for item in matching_rules(document.text[start:end], container="table_cell",
                                                      rel=document.rel, heading=spans[0].heading))
        matches.extend(matching_rules(document.text, container="block", rel=document.rel))
        for item in matching_rules(document.rel, container="file", rel=document.rel):
            matches.append(replace(item, start=0, end=len(document.text)))
    return tuple(sorted(set(matches), key=lambda item: (item.start, item.end, item.rule_id)))


def apply_ownership(document, catalog):
    from ..markdown.segment_builder import _context, _span_id

    matches = document_matches(document, catalog)
    relevant = [item for item in matches if any(span.kind == "prose" and item.start < span.end
                                               and item.end > span.start for span in document.spans)]
    review = next((item for item in relevant if item.action == "review"), None)
    if review and not current_view().get("explain_review"):
        line = document.text.count("\n", 0, review.start) + 1
        raise ClassificationError(f"{document.rel}:{line}: {review.rule_id}: {review.reason}")
    segments, previous_evidence = [], None
    for span in document.spans:
        boundaries = {span.start, span.end}
        for item in relevant:
            if item.start < span.end and item.end > span.start:
                boundaries.update((max(span.start, item.start), min(span.end, item.end)))
        if span.kind == "prose":
            edges = sorted(boundaries)
            for start, end in zip(edges, edges[1:]):
                value = document.text[start:end]
                boundaries.update((start + len(value) - len(value.lstrip()),
                                   end - len(value) + len(value.rstrip())))
        points = sorted(boundaries)
        for start, end in zip(points, points[1:]):
            protected = span.kind == "immutable" or any(
                item.action == "preserve" and item.start <= start and end <= item.end for item in relevant
            )
            kind = "immutable" if protected or not document.text[start:end].strip() else "prose"
            current_evidence = tuple(item.rule_id for item in relevant if item.start < end and item.end > start)
            if (current_evidence == previous_evidence and segments
                    and segments[-1].end == start and segments[-1].kind == kind and (
                segments[-1].line_index, segments[-1].cell_index, segments[-1].heading
            ) == (span.line_index, span.cell_index, span.heading)):
                previous = segments.pop()
                start = previous.start
            segments.append(replace(span, start=start, end=end, kind=kind,
                                    text=document.text[start:end], context=_context(document.text, start, end)))
            previous_evidence = current_evidence
    spans = tuple(replace(span, span_id=_span_id(document.rel, index, span.text)) for index, span in enumerate(segments))
    return replace(document, spans=spans, content_catalog_sha256=catalog.digest, content_profile=catalog.profile)


def explain(document, catalog):
    from ..campaign.span_selection import _required_narrative_spans
    from .authoring_units import authoring_units, part_authority

    with using_catalog(catalog):
        required = {span.span_id for span in _required_narrative_spans(document)}
        decisions = []
        units = authoring_units(document, decisions=decisions)
        parts = part_authority(units)
    matches = document_matches(document, catalog)
    byte_offsets, cursor = [len(document.bom)], len(document.bom)
    for char in document.text:
        cursor += len(char.encode("utf-8"))
        byte_offsets.append(cursor)
    rows = []
    for span in document.spans:
        evidence = [match for match in matches if match.start < span.end and match.end > span.start]
        action = "rewrite" if span.span_id in required else "preserve"
        if span.kind == "prose" and any(match.action == "review" for match in evidence):
            action = "review"
        reason = "eligible narrative" if action == "rewrite" else (
            "structural syntax or source-owned literal" if span.kind == "immutable" else "not selected by authoring policy")
        rows.append({"span_id": span.span_id, "action": action, "start": span.start, "end": span.end,
                     "byte_start": byte_offsets[span.start], "byte_end": byte_offsets[span.end],
                     "line": span.line_index, "column": span.start - document.text.rfind("\n", 0, span.start),
                     "content_kind": sorted({match.content_kind for match in evidence}) or [reason],
                     "rule_ids": sorted({match.rule_id for match in evidence}),
                     "reasons": sorted({match.reason for match in evidence}) or [reason], "text": span.text,
                     **parts.get(span.span_id, {})})
    return {"rel": document.rel, "source_sha256": document.source_sha256, "profile": catalog.profile,
            "catalog_sha256": catalog.digest, "byte_offset_origin": "file including BOM", "bom_bytes": len(document.bom),
            "authoring_units": units, "authoring_decisions": decisions,
            "rewrite_spans": sum(row["action"] == "rewrite" for row in rows),
            "preserved_spans": sum(row["action"] == "preserve" for row in rows),
            "review_spans": sum(row["action"] == "review" for row in rows), "ranges": rows}
