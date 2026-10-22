"""Bounded parallax prompt functions."""

from __future__ import annotations

from .history import (
    choose_continue_session,
    effective_entry_id,
    generate_session_id,
    pick_previous_run,
)
from .log import (
    UserQuit,
    is_back_command,
    is_quit_command,
)
from .prompting import (
    ask_yes_no,
    field_history,
    field_history_for_layer,
    layer_detail_default,
    pick_previous_value,
    prompt_int,
    prompt_text,
    prompt_text_with_history,
    sky_compatible_history,
    sky_detail_default,
)
from .workspace import (
    ask_matte_or_alpha,
    prompt_choice,
)
from parallax_prompt_support import (
    CONTINUE_MODES,
    DEFAULT_LAYER,
    DEFAULT_MUST_CONTAIN,
    DEFAULT_NICE_TO_HAVE,
    DEFAULT_PANELS_PLANNED,
    DEFAULT_SETTINGS,
    HistoryEntry,
    START_MODES,
    datetime,
    replace,
    ContinueSession,
    OrderedDict,
)
def pick_mode_history(history: list[HistoryEntry]) -> tuple[str | None, HistoryEntry | None]:
    """Offer mode-specific history choices for the first question.

    The user can either pick only a previous mode value or reuse a whole
    previous run as this run's defaults. Returning a HistoryEntry marks the
    whole-run reuse path.
    """
    if not history:
        print("No previous entries recorded for mode.")
        return None, None

    while True:
        print("history options:")
        print("  1. pick previous mode only")
        print("  2. reuse full previous run as defaults")
        print("  controls: Enter=back | q=quit | type number 1-2")
        answer = input("> ").strip()
        if answer == "":
            return None, None
        if is_quit_command(answer):
            raise UserQuit()
        if is_back_command(answer):
            return None, None
        if answer == "1":
            previous_modes = [
                mode for mode in field_history(history, "mode") if mode in START_MODES
            ]
            picked_mode = pick_previous_value(previous_modes, width=40)
            if picked_mode is not None:
                return picked_mode, None
        elif answer == "2":
            picked_run = pick_previous_run(history, START_MODES)
            if picked_run is not None:
                return picked_run.mode, picked_run
        else:
            print("Choose 1 or 2, or press Enter to go back.")


def default_detail_values_for_layer(
    history: list[HistoryEntry], layer: str
) -> tuple[str, str]:
    """Return sensible must/nice defaults for a layer during rollover."""
    must_history = field_history_for_layer(history, "must_contain", layer)
    nice_history = field_history_for_layer(history, "nice_to_have", layer)
    if layer == "SKY":
        must_default, _must_label = sky_detail_default(
            None, None, sky_compatible_history(must_history)
        )
        nice_default, _nice_label = sky_detail_default(
            None, None, sky_compatible_history(nice_history)
        )
        return must_default, nice_default
    must_default, _must_label = layer_detail_default(
        None, None, layer, "must_contain", must_history, DEFAULT_MUST_CONTAIN
    )
    nice_default, _nice_label = layer_detail_default(
        None, None, layer, "nice_to_have", nice_history, DEFAULT_NICE_TO_HAVE
    )
    return must_default, nice_default


def continue_panel_count_default(history: list[HistoryEntry], layer: str) -> int:
    """Choose a panel-count default when rolling over to a new layer."""
    for entry in reversed(history):
        if entry.layer == layer and entry.panels_planned >= 1:
            return entry.panels_planned
    return DEFAULT_PANELS_PLANNED


def build_continue_candidate(
    settings: OrderedDict[str, str],
    history: list[HistoryEntry],
    selected_session: ContinueSession,
) -> HistoryEntry:
    """Create the proposed next history entry for a continue session."""
    from .interview import ask_layer

    latest = selected_session.latest_entry
    if selected_session.status == "pending output":
        print("Reprinting the pending prompt; no new history line will be added.")
        return replace(latest, reprint_only=True)

    base_entry = selected_session.accepted_entry or latest
    base_index = (
        selected_session.accepted_index
        if selected_session.accepted_index is not None
        else selected_session.latest_index
    )
    parent_id = effective_entry_id(base_entry, base_index)
    session_id = generate_session_id(history)
    root_id = selected_session.root_id or parent_id

    if selected_session.status == "active":
        mode = selected_session.next_mode
        layer = base_entry.layer
        panels_planned = base_entry.panels_planned
        panel_number = selected_session.next_panel_number
        must_contain = base_entry.must_contain
        nice_to_have = base_entry.nice_to_have
        pass_type = "continue"
    else:
        layer = selected_session.next_layer
        if not layer:
            print("The selected session is complete at the final layer.")
            layer = ask_layer(DEFAULT_LAYER, "default", field_history(history, "layer"))
        mode = "new panel"
        panels_planned = prompt_int(
            "How many panels do you plan to prompt for this specific layer?",
            continue_panel_count_default(history, layer),
            minimum=1,
            previous=field_history(history, "panels_planned"),
            allow_back=False,
        )
        panel_number = 1
        must_contain, nice_to_have = default_detail_values_for_layer(history, layer)
        pass_type = "rollover"

    return HistoryEntry(
        timestamp=datetime.now().strftime("%Y-%m-%d %H:%M"),
        mode=mode,
        layer=layer,
        world=base_entry.world,
        mood=base_entry.mood,
        must_contain=must_contain,
        nice_to_have=nice_to_have,
        panels_planned=panels_planned,
        panel_number=panel_number,
        session_id=session_id,
        root_id=root_id,
        parent_id=parent_id,
        pass_type=pass_type,
    )


def confirm_continue_group(title: str, lines: list[str]) -> bool:
    """Show one continue review group and return True when accepted."""
    print()
    print(f"{title}:")
    for line in lines:
        print(f"  {line}")
    return ask_yes_no(f"Use these {title.lower()} values?", default="y")


def mark_changed(
    overrides: set[str],
    before: dict[str, object],
    after: dict[str, object],
) -> None:
    """Record every field whose value changed during a review group."""
    for key, before_value in before.items():
        if after.get(key) != before_value:
            overrides.add(key)


def review_continue_target(
    candidate: HistoryEntry, history: list[HistoryEntry]
) -> bool:
    """Review and optionally edit mode/layer/panel targeting fields."""
    from .interview import ask_layer

    accepted = confirm_continue_group(
        "Target",
        [
            f"mode: {candidate.mode}",
            f"layer: {candidate.layer}",
            f"panel: {candidate.panel_number} of {candidate.panels_planned}",
        ],
    )
    if accepted:
        return True

    original_layer = candidate.layer
    candidate.mode = prompt_choice("continue mode", CONTINUE_MODES, candidate.mode)
    candidate.layer = ask_layer(
        candidate.layer,
        "current answer",
        field_history(history, "layer"),
    )
    candidate.panels_planned = prompt_int(
        "How many panels do you plan to prompt for this specific layer?",
        candidate.panels_planned,
        minimum=1,
        previous=field_history(history, "panels_planned"),
        allow_back=False,
    )
    if candidate.panels_planned == 1:
        candidate.panel_number = 1
    else:
        candidate.panel_number = prompt_int(
            "panel_number",
            min(candidate.panel_number, candidate.panels_planned),
            minimum=1,
            maximum=candidate.panels_planned,
            previous=field_history(history, "panel_number"),
            allow_back=False,
        )
    if candidate.layer != original_layer:
        candidate.must_contain, candidate.nice_to_have = default_detail_values_for_layer(
            history, candidate.layer
        )
    return False


def review_continue_scene(
    candidate: HistoryEntry, history: list[HistoryEntry]
) -> bool:
    """Review and optionally edit world and mood for a continue run."""
    accepted = confirm_continue_group(
        "Scene",
        [f"world: {candidate.world}", f"mood: {candidate.mood}"],
    )
    if accepted:
        return True
    candidate.world = prompt_text_with_history(
        "world",
        candidate.world,
        field_history(history, "world"),
        "current answer",
        DEFAULT_SETTINGS["world"],
        allow_back=False,
    )
    candidate.mood = prompt_text_with_history(
        "mood",
        candidate.mood,
        field_history(history, "mood"),
        "current answer",
        DEFAULT_SETTINGS["mood"],
        allow_back=False,
    )
    return False


def review_continue_details(
    candidate: HistoryEntry,
    settings: OrderedDict[str, str],
    history: list[HistoryEntry],
) -> bool:
    """Review and optionally edit layer-specific must/nice details."""
    lines = [
        f"must: {candidate.must_contain or '(blank)'}",
        f"nice: {candidate.nice_to_have or '(blank)'}",
    ]
    if candidate.layer != "SKY":
        lines.append(f"matte/transparency: {settings['matte']}")
    accepted = confirm_continue_group("Layer Details", lines)
    if accepted:
        return True

    must_history = field_history_for_layer(history, "must_contain", candidate.layer)
    nice_history = field_history_for_layer(history, "nice_to_have", candidate.layer)
    if candidate.layer == "SKY":
        sky_must_history = sky_compatible_history(must_history)
        sky_nice_history = sky_compatible_history(nice_history)
        candidate.must_contain = prompt_text_with_history(
            "sky/atmosphere must-have details",
            candidate.must_contain,
            sky_must_history,
            "current answer",
            "leave blank if none",
            example_label="guidance",
            allow_back=False,
        )
        candidate.nice_to_have = prompt_text_with_history(
            "optional sky/atmosphere details",
            candidate.nice_to_have,
            sky_nice_history,
            "current answer",
            "leave blank if none",
            example_label="guidance",
            allow_back=False,
        )
    else:
        candidate.must_contain = prompt_text_with_history(
            "must_contain",
            candidate.must_contain,
            must_history,
            "current answer",
            DEFAULT_MUST_CONTAIN,
            allow_back=False,
        )
        candidate.nice_to_have = prompt_text_with_history(
            "nice_to_have",
            candidate.nice_to_have,
            nice_history,
            "current answer",
            DEFAULT_NICE_TO_HAVE,
            allow_back=False,
        )
        settings["matte"] = ask_matte_or_alpha(settings["matte"], allow_back=False)
    return False


def review_continue_settings(settings: OrderedDict[str, str]) -> tuple[bool, set[str]]:
    """Review and optionally edit output and silent settings for continue."""
    keys = (
        "output_folder",
        "art_style",
        "palette",
        "light",
        "canvas",
        "crop_target",
        "groundline_pct",
    )
    accepted = confirm_continue_group(
        "Output/Settings",
        [f"{key}: {settings[key]}" for key in keys],
    )
    if accepted:
        return True, set()

    before = {key: settings[key] for key in keys}
    settings["output_folder"] = prompt_text("output_folder", settings["output_folder"])
    settings["art_style"] = prompt_text("art_style", settings["art_style"])
    settings["palette"] = prompt_text("palette", settings["palette"])
    settings["light"] = prompt_text("light", settings["light"])
    settings["canvas"] = prompt_text("canvas", settings["canvas"])
    settings["crop_target"] = prompt_text("crop_target", settings["crop_target"])
    settings["groundline_pct"] = str(
        prompt_int(
            "groundline_pct",
            settings["groundline_pct"],
            minimum=0,
            maximum=100,
        )
    )
    changed = {
        key for key, before_value in before.items() if settings[key] != before_value
    }
    return False, changed


def format_review_metadata(review: dict[str, str]) -> str:
    """Serialize grouped continue review decisions for the history log."""
    return ",".join(f"{key}:{review[key]}" for key in ("target", "scene", "details", "settings"))


def ask_continue_run(
    settings: OrderedDict[str, str], history: list[HistoryEntry]
) -> HistoryEntry | None:
    """Run the continue workflow and return the proposed HistoryEntry."""
    selected_session = choose_continue_session(settings, history)
    if selected_session is None:
        return None

    candidate = build_continue_candidate(settings, history, selected_session)
    if candidate.reprint_only:
        return candidate
    review: dict[str, str] = {}
    overrides: set[str] = set()

    before = {
        "mode": candidate.mode,
        "layer": candidate.layer,
        "panels_planned": candidate.panels_planned,
        "panel_number": candidate.panel_number,
    }
    accepted = review_continue_target(candidate, history)
    review["target"] = "y" if accepted else "n"
    mark_changed(
        overrides,
        before,
        {
            "mode": candidate.mode,
            "layer": candidate.layer,
            "panels_planned": candidate.panels_planned,
            "panel_number": candidate.panel_number,
        },
    )

    before = {"world": candidate.world, "mood": candidate.mood}
    accepted = review_continue_scene(candidate, history)
    review["scene"] = "y" if accepted else "n"
    mark_changed(overrides, before, {"world": candidate.world, "mood": candidate.mood})

    before = {
        "must": candidate.must_contain,
        "nice": candidate.nice_to_have,
        "matte": settings["matte"],
    }
    accepted = review_continue_details(candidate, settings, history)
    review["details"] = "y" if accepted else "n"
    mark_changed(
        overrides,
        before,
        {
            "must": candidate.must_contain,
            "nice": candidate.nice_to_have,
            "matte": settings["matte"],
        },
    )

    accepted, setting_changes = review_continue_settings(settings)
    review["settings"] = "y" if accepted else "n"
    overrides.update(setting_changes)

    candidate.review = format_review_metadata(review)
    candidate.overrides = "none" if not overrides else ",".join(sorted(overrides))
    return candidate

__all__ = tuple(name for name in globals() if not name.startswith("__"))
