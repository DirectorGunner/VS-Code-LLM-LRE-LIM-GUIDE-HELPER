"""Bind every submitted patch to the source span it claims, in the order the source defines."""

from __future__ import annotations

from .verdicts import Finding
from .verdicts import _finding
from collections.abc import Mapping
from collections.abc import Sequence
from typing import Any


def _patch_identity(
    parsed_patches: Sequence[Any],
    prose_spans: Sequence[Any],
    all_by_id: Mapping[str, Any],
    prose_by_id: Mapping[str, Any],
    schema_findings: Sequence[Finding],
) -> tuple[dict[str, str], list[Finding], bool]:
    """Return the patch map, the identity findings it raised, and whether identity is fatal."""

    blocking: list[Finding] = []
    patch_map: dict[str, str] = {}
    identity_fatal = bool(schema_findings)
    for patch in parsed_patches:
        if patch.span_id in patch_map:
            # Sequence inputs preserve duplicates until this exact check.
            blocking.append(
                _finding(
                    "ORG",
                    "ORG_PATCH_DUPLICATE",
                    "A span may be patched at most once.",
                    span_id=patch.span_id,
                )
            )
            identity_fatal = True
            continue
        if patch.span_id not in all_by_id:
            blocking.append(
                _finding(
                    "SRC",
                    "SRC_SPAN_UNKNOWN",
                    "Patch refers to a span not defined by the pristine source.",
                    span_id=patch.span_id,
                )
            )
            identity_fatal = True
            continue
        if patch.span_id not in prose_by_id:
            blocking.append(
                _finding(
                    "FID",
                    "FID_IMMUTABLE_SPAN_PATCH",
                    "Only source-defined prose spans may be patched.",
                    span_id=patch.span_id,
                    kind=all_by_id[patch.span_id].kind,
                )
            )
            identity_fatal = True
            continue
        try:
            patch.replacement_text.encode("utf-8", errors="strict")
        except UnicodeEncodeError as exc:
            blocking.append(
                _finding(
                    "ENC",
                    "ENC_PATCH_UTF8",
                    "Patch replacement_text contains a Unicode surrogate and is not strict UTF-8.",
                    span_id=patch.span_id,
                    start=exc.start,
                    end=exc.end,
                )
            )
            identity_fatal = True
            continue
        patch_map[patch.span_id] = patch.replacement_text

    source_order = {span.span_id: index for index, span in enumerate(prose_spans)}
    known_patch_ids = [item.span_id for item in parsed_patches if item.span_id in source_order]
    if known_patch_ids != sorted(known_patch_ids, key=source_order.__getitem__):
        blocking.append(
            _finding(
                "ORG",
                "ORG_PATCH_ORDER",
                "Patches must follow source-defined prose-span order.",
                expected=sorted(known_patch_ids, key=source_order.__getitem__),
                actual=known_patch_ids,
            )
        )
        identity_fatal = True

    return patch_map, blocking, identity_fatal
