"""Bounded parallax prompt functions."""

from __future__ import annotations

from .history import (
    reference_panels_section,
)
from .prompting import (
    is_sky_compatible_detail,
)
from .workspace import (
    is_transparency_matte,
)
from parallax_prompt_support import (
    CLOSING_MARKER,
    CROP_PROTECTION_PCT,
    LAYER_RECIPES,
    NEW_LAYER_SNIPPET,
    OPENING_MARKER,
    PROMPT_TEMPLATE,
    TILEABLE_BY_LAYER,
    replace,
    HistoryEntry,
    OrderedDict,
    PillowStatus,
)
def matte_prompt_instruction(matte: str) -> str:
    """Describe the selected matte or transparency requirement for the prompt."""
    if is_transparency_matte(matte):
        return (
            "Request true PNG transparency outside the artwork using a real alpha "
            "channel. Do not fake transparency with checkerboard, gray squares, "
            "painted emptiness, or a background color. If the image tool cannot "
            "produce true transparency, say so in one sentence and use the closest "
            "supported option."
        )
    return (
        "Every area outside the artwork is one flat, even, edge-to-edge field of "
        f"{matte}. This is a clean keying matte, like a sticker sheet. The matte "
        "stays perfectly empty: no specks, no texture, no gradient, and no shadows "
        "cast onto it."
    )


def layer_brief_lines(settings: OrderedDict[str, str], run: HistoryEntry) -> str:
    """Build the BRIEF-only lines that differ by parallax layer."""
    if run.layer == "SKY":
        lines = [
            "- Layer content: sky and atmosphere only. Do not add specific sky "
            "objects unless they are explicitly listed below as user-requested "
            "sky/atmosphere details.",
            "- Background fill: sky/atmosphere fills the whole canvas edge to edge.",
        ]
        if is_sky_compatible_detail(run.must_contain):
            lines.append(
                f"- User-requested sky/atmosphere must-have details: {run.must_contain}"
            )
        if is_sky_compatible_detail(run.nice_to_have):
            lines.append(
                f"- User-requested sky/atmosphere nice-to-have details: {run.nice_to_have}"
            )
        return "\n".join(lines)
    return "\n".join(
        (
            f"- Must contain: {run.must_contain}",
            f"- Nice to have: {run.nice_to_have}",
            f"- Matte or transparency: {matte_prompt_instruction(settings['matte'])}",
        )
    )


def composition_block(settings: OrderedDict[str, str], run: HistoryEntry) -> str:
    """Build the COMPOSITION section for exactly one layer type."""
    if run.layer == "SKY":
        return "\n".join(
            (
                "- Straight-on side-scroller sky/atmosphere layer only. The sky "
                "fills the entire canvas with no groundline, no terrain band, no "
                "horizon line, no vanishing point, no camera tilt, and no perspective.",
                "- Keep any user-requested sky/atmosphere details fully inside the "
                "frame and out of the top and bottom crop-protection zones.",
                "- Scale, value, and texture stay consistent from left to right; no "
                "object grows or shrinks with perspective.",
            )
        )
    if run.layer == "FAR BACKGROUND":
        return "\n".join(
            (
                "- Straight-on side-scroller far-background layer only: pale distant "
                "mountain and faint treeline silhouettes as one horizontal scenery "
                f"band around {settings['groundline_pct']}% of frame height.",
                "- No painted sky behind it; the selected matte or true transparency "
                "fills everything above and below the distant band.",
                "- Keep detail low, hazy, and distant. No near objects, no foreground "
                "plants, no main terrain, and no camera perspective.",
            )
        )
    if run.layer == "BACKGROUND":
        return "\n".join(
            (
                "- Straight-on side-scroller background layer only: mid-distance "
                "forested hills, cliff faces, and far ruins as one horizontal "
                f"scenery band around {settings['groundline_pct']}% of frame height.",
                "- No painted sky behind it; the selected matte or true transparency "
                "fills everything above and below the scenery band.",
                "- Moderate detail only. No near-ground detail, no foreground strip, "
                "no main playable terrain, and no perspective.",
            )
        )
    if run.layer == "FOREGROUND":
        return "\n".join(
            (
                "- Straight-on side-scroller foreground strip only: nearest decoration "
                "along the lower part of the frame, with oversized grass tufts, "
                "leaves, vines, and rocks where appropriate.",
                "- The strip may bleed off the bottom edge. The selected matte or true "
                "transparency fills empty space above and around the strip.",
                "- No sky, no horizon, no distant mountains, no background scenery, "
                "and no playable main terrain band.",
            )
        )
    return "\n".join(
        (
            "- Straight-on side view, like a classic 2D platformer background: the "
            f"main terrain reads as a level horizontal band at about {settings['groundline_pct']}% "
            "of frame height. Zero perspective, zero vanishing point, zero camera "
            "tilt, zero diagonal horizon.",
            "- One consistent scale: a tree at the right edge is the same size as a "
            "tree at the left edge.",
            "- The terrain band and its silhouette run unbroken from the left edge "
            "to the right edge, so this panel can sit beside a neighboring panel.",
            "- Every important object sits fully inside the frame; only the continuing "
            "terrain band touches the left and right edges.",
            "- No sky, no horizon, and no distant mountains behind the artwork.",
        )
    )


def exclude_extra_for_layer(run: HistoryEntry) -> str:
    """Return layer-specific hard exclusions appended to the common list."""
    if run.layer == "SKY":
        return (
            ", ground, terrain, structures, ruins, sci-fi tech, foliage, trees, "
            "plants, flowers, moss, water"
        )
    if run.layer in {"FAR BACKGROUND", "BACKGROUND"}:
        return ", painted sky, foreground objects, near-ground detail, UI-like alpha checkerboards"
    if run.layer == "FOREGROUND":
        return ", sky, horizon, distant mountains, background scenery"
    return ", sky, horizon, distant mountains, UI-like alpha checkerboards"


def final_check_for_layer(run: HistoryEntry) -> str:
    """Return the layer-specific final self-check sentence."""
    if run.layer == "SKY":
        return (
            "only sky content appears; the sky fills the whole canvas; one light "
            "direction; no groundline, terrain, structures, foliage, tech, water, "
            "or matte; nothing from EXCLUDE."
        )
    if run.layer in {"FAR BACKGROUND", "BACKGROUND"}:
        return (
            "every required item that belongs in this distance layer is present; "
            "no sky appears; selected matte or true transparency is clean; one "
            "light direction; level horizontal scenery band; nothing from EXCLUDE."
        )
    if run.layer == "FOREGROUND":
        return (
            "every required item that belongs in this foreground strip is present; "
            "no sky or distant background appears; selected matte or true transparency "
            "is clean; one light direction; nothing from EXCLUDE."
        )
    return (
        "every Must contain item is present; only this layer's content appears; "
        "selected matte or true transparency is clean; one light direction; level "
        "groundline; nothing from EXCLUDE."
    )


def composition_extra_for_mode(active_mode: str, layer: str, panels_planned: int) -> str:
    """Return any automatic tile/continuation rule for a mode and layer pair."""
    if active_mode == "tileable panel" or panels_planned > 1:
        return TILEABLE_BY_LAYER[layer] + "\n"
    return ""


def intro_note_for_layer(layer: str) -> str:
    """Return the prompt intro note that matches the selected layer.

    SKY fills the whole canvas and has no matte or alpha requirement, so it
    avoids transparency fallback language that only matters to cut-out layers.
    """
    if layer == "SKY":
        return "Generate exactly one image from the requirements below."
    return (
        "Generate exactly one image from the requirements below. If your image tool\n"
        "cannot honor true transparency or the requested canvas ratio, say so in one\n"
        "sentence and use the closest supported option. Never fake transparency with a\n"
        "checkerboard pattern, gray squares, or a painted placeholder background."
    )


def build_prompt(
    settings: OrderedDict[str, str],
    run: HistoryEntry,
    mode: str | None = None,
    history: list[HistoryEntry] | None = None,
) -> str:
    """Build the self-contained image prompt for one mode and history entry.

    The optional mode parameter lets follow-up prompts reuse the same run data
    while changing how the prompt is framed.
    """
    active_mode = mode or run.mode

    full_prompt = PROMPT_TEMPLATE.format(
        intro_note=intro_note_for_layer(run.layer),
        layer_recipe=LAYER_RECIPES[run.layer],
        world=run.world,
        mood=run.mood,
        art_style=settings["art_style"],
        palette=settings["palette"],
        light=settings["light"],
        layer_brief=layer_brief_lines(settings, run),
        canvas=settings["canvas"],
        crop_target=settings["crop_target"],
        crop_protection_pct=CROP_PROTECTION_PCT,
        composition_block=composition_block(settings, run),
        composition_extra=composition_extra_for_mode(
            active_mode, run.layer, run.panels_planned
        ),
        exclude_extra=exclude_extra_for_layer(run),
        final_check=final_check_for_layer(run),
    )

    if active_mode in {"extend right", "extend left"}:
        direction = "RIGHT" if active_mode == "extend right" else "LEFT"
        references = reference_panels_section(settings, history or [], run)
        return (
            f"{full_prompt}\n\n"
            f"{references}\n\n"
            f"{build_extend_snippet(settings, run, direction)}"
        )

    if active_mode == "new layer, same world":
        return f"{NEW_LAYER_SNIPPET}\n\n{full_prompt}"

    return full_prompt


def build_extend_snippet(
    settings: OrderedDict[str, str], run: HistoryEntry, direction: str
) -> str:
    """Build the seam-continuation text for extending left or right.

    The direction decides which edge of the new panel should match which edge
    of the already accepted panel. Layer wording avoids applying terrain rules
    to sky or background-only layers.
    """
    if direction == "RIGHT":
        new_edge = "LEFT"
        attached_edge = "RIGHT"
    else:
        new_edge = "RIGHT"
        attached_edge = "LEFT"

    if run.layer == "SKY":
        layer_continuity = (
            "continue the sky/atmosphere color, value, texture, and any "
            "user-requested sky detail across the seam; do not add ground, "
            "terrain, structures, foliage, water, or matte"
        )
    elif run.layer in {"FAR BACKGROUND", "BACKGROUND"}:
        layer_continuity = (
            "continue the horizontal scenery band at the same vertical placement "
            "and keep the selected matte or true transparency clean above and below it"
        )
    elif run.layer == "FOREGROUND":
        layer_continuity = (
            "continue the foreground strip at the same lower-frame placement and "
            "keep the selected matte or true transparency clean around it"
        )
    else:
        layer_continuity = (
            f"continue the terrain band at about {settings['groundline_pct']}% of frame "
            "height and keep the selected matte or true transparency clean around it"
        )

    return (
        f"Use the reference panel paths above. Create the NEXT panel to the {direction} as a\n"
        "brand-new composition - do not copy, mirror, or re-render any reference image.\n"
        "Reuse the full BRIEF above exactly: same world, style, palette, light,\n"
        "canvas, crop protection, object scale, and layer-specific rules. At the\n"
        f"new panel's {new_edge} edge, continue what the immediate seam reference's {attached_edge}\n"
        f"edge shows: {layer_continuity}. Everything else in the panel is new artwork."
    )


def build_output(
    settings: OrderedDict[str, str],
    run: HistoryEntry,
    history: list[HistoryEntry] | None = None,
    pillow_status: PillowStatus | None = None,
) -> str:
    """Assemble the full terminal output for one run.

    The output includes the prompt markers, workflow instructions, and save
    footer. Later panel prompts are generated after accepted image files exist.
    """
    from .artifacts import build_workflow_instructions, output_image_paths
    from .output import verify_no_brackets, verify_prompt

    prompt = build_prompt(settings, run, history=history)
    verify_prompt(prompt)
    workflow = build_workflow_instructions(settings, run, pillow_status=pillow_status)
    verify_no_brackets(workflow)
    _panel_relative_path, panel_absolute_path = output_image_paths(settings, run)

    lines = [
        OPENING_MARKER,
        prompt,
        "",
        workflow,
        CLOSING_MARKER,
        f"save accepted output to {panel_absolute_path}",
    ]

    if run.panels_planned > run.panel_number:
        lines.extend(
            (
                "",
                (
                    "After accepting and saving this panel, rerun this script and "
                    "choose continue so the next prompt can include verified "
                    "reference panel paths."
                ),
            )
        )

    return "\n".join(lines)


def build_output_safely(
    settings: OrderedDict[str, str],
    run: HistoryEntry,
    history: list[HistoryEntry] | None = None,
    pillow_status: PillowStatus | None = None,
) -> str | None:
    """Build output and convert prompt verification failures into None.

    This lets the main flow fail cleanly without appending a bad run to history.
    """
    try:
        return build_output(settings, run, history, pillow_status)
    except RuntimeError as exc:
        print(f"Prompt failed verification and was not emitted: {exc}")
        return None


def build_follow_up_prompt(
    settings: OrderedDict[str, str],
    run: HistoryEntry,
    history: list[HistoryEntry] | None = None,
) -> str:
    """Build the next extension prompt when reference image files already exist.

    Normal output no longer prints speculative follow-ups because references
    must point to verified accepted images.
    """
    follow_up_run = replace(
        run,
        mode="extend right",
        panel_number=min(run.panel_number + 1, run.panels_planned),
    )
    return build_prompt(settings, follow_up_run, history=history)

__all__ = tuple(name for name in globals() if not name.startswith("__"))
