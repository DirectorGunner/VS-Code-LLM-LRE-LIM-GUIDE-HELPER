"""Savmi annotation support."""
from __future__ import annotations

from typing import Any
from kaizen_components.denials import KaizenDenied
from kaizen_components import message_display as display
from kaizen_components.denial_display import attach_denial
from kaizen_components.savmi.request import _limit


def _layer_capture(value):
    """Keep opaque formatting while translating an exact declared family identity."""
    captured = display.capture(value)
    if type(value) is not str:
        return captured
    if value == 'scope':
        message = display.text('family.scope')
    elif value == 'adapt':
        message = display.text('family.adapt')
    elif value == 'verify':
        message = display.text('family.verify')
    elif value == 'manage':
        message = display.text('family.manage')
    elif value == 'improve':
        message = display.text('family.improve')
    else:
        return captured
    return display.Capture(captured.canonical, message)


def own_layer_payload(leaf, payload: dict) -> dict:
    """Pin an annotation to the writing family's own layer.

    `owning_layer` is decided by which family the caller invoked, never by the payload. A caller
    that names a different layer is denied rather than silently corrected, because a model writing
    a VERIFY finding through the ADAPT surface is asserting an adjudication it did not perform.
    """

    declared = payload.get("owning_layer")
    if declared is not None and str(declared).strip().lower() != leaf.family:
        action = display.text('core.shared_residual.annotation_layer', command_layer=_layer_capture(declared),
            area=display.capture(display.text('area.annotation')), annotation_layer=_layer_capture(declared))
        raise attach_denial(KaizenDenied(
            "DENIED_ANNOTATION_LAYER_NOT_OWNED",
            {"declared": declared, "family": leaf.family, "required_action": action.canonical},
            exit_code=2,
        ), required_action=action)
    return {**payload, "owning_layer": leaf.family}


def annotation_search(options: dict) -> dict[str, Any]:
    """One search over notes: lexical by --query, or positional by --id and/or --match."""

    from kaizen_components.annotation_records import (
        code_axis_annotations,
        dual_axis_annotations,
        list_annotations,
        proximity_annotations,
        search_annotations,
    )

    query = options.get("--query")
    anchor = options.get("--id")
    match = options.get("--match")
    limit = _limit(options) or 100
    if query and (anchor or match):
        action = display.text('core.shared_residual.annotation_search',
            query=display.capture(display.text('flag.query')), identity=display.capture(display.text('flag.id')),
            match=display.capture(display.text('flag.match')))
        raise attach_denial(KaizenDenied("DENIED_ANNOTATION_SEARCH_MODE", {"required_action": action.canonical},
                                        exit_code=2), required_action=action)
    if anchor and match:
        # One combined dual-axis read, deduplicated by id.
        return dual_axis_annotations(anchor, match, limit)
    if anchor:
        # Nearest-first up the work hierarchy from the anchored position.
        return proximity_annotations(anchor, limit)
    if match:
        # Note locality from a path[:line] position.
        return code_axis_annotations(match, limit)
    if query:
        return search_annotations({"query": query}, limit)
    return list_annotations({}, limit)


__all__ = ['annotation_search', 'own_layer_payload']
