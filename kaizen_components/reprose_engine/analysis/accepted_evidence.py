"""Read accepted patch evidence from finished task rows, or recover it from the rendered bytes, without weakening
verifier authority.

A finished author task's row holds the patches its completion accepted. The replay re-verifies them, and the
completion record's candidate digest authenticates them. When the row holds none, or their span authority changed,
the patches are recovered from the rendered bytes the record pins. Malformed patches are an error, never recovered.
"""

from __future__ import annotations

from hashlib import sha256
from pathlib import Path
from pathlib import PurePosixPath
from typing import Any
from typing import Mapping
from typing import Sequence

from kaizen_components.paths import shown_error
from kaizen_components.language_text import word
from . import rejection_reader
from . import rejection_text
from ..campaign.configuration import Campaign
from ..campaign.configuration import ENGINE_COMPLETION_KIND
from ..campaign.configuration import PipelineError
from ..campaign.configuration import PreparedSource
from ..campaign.configuration import _normalise_rel
from ..markdown.document_api import _validate_patch_text
from ..markdown.document_api import render_document
from ..verification.publication_render import _publication_render


class ReconstructionMismatch(PipelineError):
    """Authenticated output cannot preserve a source-owned line or fixed anchor."""

    def __init__(self, line_index: int, source_line: str, candidate_line: str, *,
                 protected_text: str | None = None, anchor_index: int | None = None) -> None:
        message = (f"rendered reconstruction changed unowned line {line_index}" if protected_text is None
                   else rejection_text.text("protected_bytes_changed", line_index=line_index))
        super().__init__(message)
        self.details = {
            "line_index": line_index,
            "source_line": source_line,
            "candidate_line": candidate_line,
        }
        if protected_text is not None:
            self.details.update(protected_text=protected_text, anchor_index=anchor_index)


def recorded_patches(evidence: Mapping[str, Any]) -> list[dict[str, str]]:
    """Return the accepted patches a finished task row holds, each as its span ID and replacement text in that order,
    the order a runner's patches carry. A row whose patches are not that shape refuses."""

    patches = evidence.get("patches")
    if not isinstance(patches, list):
        raise PipelineError("finished task row holds no accepted patches")
    rows: list[dict[str, str]] = []
    for index, patch in enumerate(patches):
        if (
            not isinstance(patch, Mapping)
            or set(patch) != {"span_id", "replacement_text"}
            or not isinstance(patch["span_id"], str)
            or not isinstance(patch["replacement_text"], str)
        ):
            raise PipelineError(f"accepted patch {index} on the finished task row has an invalid schema")
        rows.append({"span_id": patch["span_id"], "replacement_text": patch["replacement_text"]})
    return rows


def read_rendered_evidence(
    campaign: Campaign, evidence: Mapping[str, Any]
) -> bytes:
    """Read the rendered bytes a completion record pins through their declared held working root."""

    record = evidence.get("record")
    if not isinstance(record, Mapping):
        raise PipelineError("accepted rendered evidence has no completion record")
    kind = record.get("kind")
    if type(kind) is not str:
        raise PipelineError("accepted rendered evidence kind is invalid")
    if kind == ENGINE_COMPLETION_KIND:
        working_root = campaign.working_root
    else:
        shape = campaign.accepted_completions.get(kind)
        if shape is None:
            raise PipelineError("accepted rendered evidence kind is undeclared")
        working_root = shape.working_root
    canonical = _normalise_rel(record.get("rel"), campaign.skill)
    relative = PurePosixPath(canonical).parts[1:]
    expected_path = working_root.joinpath(*relative)
    recorded_path = evidence.get("rendered_path")
    if type(recorded_path) is not str or Path(recorded_path) != expected_path:
        raise PipelineError("accepted rendered evidence path is not canonical")
    expected_size = record.get("rendered_bytes")
    if type(expected_size) is not int or expected_size < 0:
        raise PipelineError("accepted rendered evidence size is invalid")
    path, raw = rejection_reader.read_bounded_relative(
        working_root,
        relative,
        max_bytes=expected_size,
        label=word('runtime.reprose_engine.answer.accepted_rendered_evidence'),
    )
    if path != expected_path or len(raw) != expected_size:
        raise PipelineError("accepted rendered evidence size changed during replay")
    if sha256(raw).hexdigest() != record.get("rendered_sha256"):
        raise PipelineError("accepted rendered evidence digest changed during replay")
    return raw


def _published_candidate(source_raw: bytes, rel: str, rendered_raw: bytes) -> bytes:
    baseline, findings = _publication_render(rel, source_raw, source_raw)
    if findings or baseline is None:
        raise PipelineError("cannot reverse the authenticated publication transform")
    if baseline == source_raw:
        return rendered_raw
    prefix = 0
    limit = min(len(source_raw), len(baseline))
    while prefix < limit and source_raw[prefix] == baseline[prefix]:
        prefix += 1
    suffix = 0
    while (
        suffix < len(source_raw) - prefix
        and suffix < len(baseline) - prefix
        and source_raw[-suffix - 1] == baseline[-suffix - 1]
    ):
        suffix += 1
    removed_end = len(source_raw) - suffix
    if source_raw[:prefix] + source_raw[removed_end:] != baseline:
        raise PipelineError("publication transform is not one reversible deletion")
    if rendered_raw[:prefix] != source_raw[:prefix]:
        raise PipelineError("rendered bytes changed before the publication marker")
    return rendered_raw[:prefix] + source_raw[prefix:removed_end] + rendered_raw[prefix:]


def _lines(text: str) -> tuple[tuple[int, int], ...]:
    rows: list[tuple[int, int]] = []
    start = 0
    while start < len(text):
        cr = text.find("\r", start)
        lf = text.find("\n", start)
        endings = [index for index in (cr, lf) if index >= 0]
        if not endings:
            rows.append((start, len(text)))
            break
        end = min(endings)
        if text[end] == "\r" and end + 1 < len(text) and text[end + 1] == "\n":
            end += 1
        rows.append((start, end + 1))
        start = end + 1
    return tuple(rows)


def _line_replacements(
    document: Any,
    spans: Sequence[Any],
    source_line: str,
    candidate_line: str,
    line_start: int,
) -> list[str]:
    fixed: list[str] = []
    cursor = line_start
    for span in spans:
        fixed.append(document.text[cursor:span.start])
        cursor = span.end
    fixed.append(document.text[cursor:line_start + len(source_line)])
    # A permissive exact embedding ignores patch grammar and permits empty prose.
    # Failure even here proves fixed bytes changed; successful embedding proves no patch.
    cursor = 0
    for index, anchor in enumerate(fixed):
        if index == 0:
            found = 0 if candidate_line.startswith(anchor) else -1
        elif index == len(fixed) - 1:
            found = len(candidate_line) - len(anchor) if candidate_line.endswith(anchor) else -1
        else:
            found = candidate_line.find(anchor, cursor)
        if found < cursor:
            raise ReconstructionMismatch(spans[0].line_index, source_line, candidate_line,
                                         protected_text=anchor, anchor_index=index)
        cursor = found + len(anchor)
    solutions: list[list[str]] = []
    explored = 0

    def visit(index: int, position: int, values: list[str]) -> None:
        nonlocal explored
        if len(solutions) > 1:
            return
        explored += 1
        if explored > 10_000:
            raise PipelineError("rendered reconstruction exceeded its ambiguity bound")
        anchor = fixed[index + 1]
        if index == len(spans) - 1:
            end = len(candidate_line) - len(anchor)
            positions = [end] if end >= position and candidate_line.endswith(anchor) else []
        elif not anchor:
            raise PipelineError("adjacent editable spans cannot be reconstructed")
        else:
            positions = []
            found = candidate_line.find(anchor, position)
            while found >= 0:
                positions.append(found)
                found = candidate_line.find(anchor, found + 1)
        for found in positions:
            replacement = candidate_line[position:found]
            try:
                _validate_patch_text(document, spans[index], replacement)
            except (TypeError, ValueError):
                continue
            next_values = [*values, replacement]
            if index == len(spans) - 1:
                solutions.append(next_values)
            else:
                visit(index + 1, found + len(anchor), next_values)

    visit(0, len(fixed[0]), [])
    if len(solutions) != 1:
        state = "ambiguous" if solutions else "incompatible"
        raise PipelineError(
            f"rendered reconstruction is {state} at line {spans[0].line_index}"
        )
    return solutions[0]


def reconstruct_patches(
    prepared: PreparedSource, rendered_raw: bytes
) -> list[dict[str, str]]:
    """Recover unique patches from the final rendered bytes a completion record authenticates."""

    candidate_raw = _published_candidate(prepared.source_raw, prepared.rel, rendered_raw)
    prefix = prepared.document.bom
    if not candidate_raw.startswith(prefix):
        raise PipelineError("rendered reconstruction changed the source BOM")
    try:
        candidate_text = candidate_raw[len(prefix):].decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        raise PipelineError(f"rendered reconstruction is not strict UTF-8: {shown_error(exc)}") from exc
    source_ranges = _lines(prepared.document.text)
    candidate_ranges = _lines(candidate_text)
    if len(source_ranges) != len(candidate_ranges):
        raise PipelineError("rendered reconstruction changed the line count")
    required = {span.span_id: span for span in prepared.required_spans}
    by_line: dict[int, list[Any]] = {}
    for span in prepared.required_spans:
        by_line.setdefault(span.line_index, []).append(span)
    replacements: dict[str, str] = {}
    for line_index, ((source_start, source_end), (candidate_start, candidate_end)) in enumerate(
        zip(source_ranges, candidate_ranges), start=1
    ):
        source_line = prepared.document.text[source_start:source_end]
        candidate_line = candidate_text[candidate_start:candidate_end]
        spans = by_line.get(line_index, [])
        if not spans:
            if source_line != candidate_line:
                raise ReconstructionMismatch(line_index, source_line, candidate_line)
            continue
        values = _line_replacements(
            prepared.document, spans, source_line, candidate_line, source_start
        )
        replacements.update(zip((span.span_id for span in spans), values))
    if set(replacements) != set(required):
        raise PipelineError("rendered reconstruction did not cover every required span")
    patch_rows = [
        {"span_id": span.span_id, "replacement_text": replacements[span.span_id]}
        for span in prepared.required_spans
    ]
    if render_document(
        prepared.document,
        {row["span_id"]: row["replacement_text"] for row in patch_rows},
    ) != candidate_raw:
        raise PipelineError("reconstructed patches do not reproduce prepublication bytes")
    return patch_rows
