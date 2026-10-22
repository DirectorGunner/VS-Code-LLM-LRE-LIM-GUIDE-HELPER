"""Bounded parallax prompt functions."""

from __future__ import annotations

from .continuation import (
    ask_continue_run,
    pick_mode_history,
)
from .history import (
    print_mode_menu,
    resolve_mode,
)
from .log import (
    GoBack,
    handle_navigation_command,
    is_int,
    write_log,
)
from .prompting import (
    default_source_label,
    field_history,
    field_history_for_layer,
    format_prompt_controls,
    layer_detail_default,
    pick_previous_value,
    prompt_block,
    prompt_int,
    prompt_text_with_history,
    sky_compatible_history,
    sky_detail_default,
)
from .workspace import (
    ask_matte_or_alpha,
    walk_settings,
)
from parallax_prompt_support import (
    CONTINUE_MODE_NUMBER,
    DEFAULT_LAYER,
    DEFAULT_MUST_CONTAIN,
    DEFAULT_NICE_TO_HAVE,
    DEFAULT_PANELS_PLANNED,
    DEFAULT_PANEL_NUMBER,
    DEFAULT_SETTINGS,
    HistoryEntry,
    LAYER_RECIPES,
    datetime,
    OrderedDict,
    PillowStatus,
)
def ask_mode(
    settings: OrderedDict[str, str],
    history: list[HistoryEntry],
    pillow_status: PillowStatus | None,
) -> tuple[str, HistoryEntry | None, HistoryEntry | None]:
    """Ask for the run mode or handle the single-letter control commands.

    Returns the chosen mode, an optional template run, and an optional complete
    continue-run candidate. Commands: c continues a session, r (or last)
    reprints the previous prompt, s edits settings, h opens history choices.
    """
    from .output import emit_output
    from .prompt import build_output_safely

    template: HistoryEntry | None = None
    print_mode_menu()
    while True:
        answer = prompt_block(
            "mode",
            [("default", settings["mode"])],
            format_prompt_controls(
                history=True,
                typed="type number/mode",
                allow_back=False,
                extra=(f"{CONTINUE_MODE_NUMBER}/c=continue", "r=last", "s=settings"),
            ),
        ).lower()
        if handle_navigation_command(answer, allow_back=False):
            continue
        value = settings["mode"] if answer == "" else answer
        if value in {"r", "last"}:
            if not history:
                print("No previous run is available in the log.")
                continue
            output = build_output_safely(
                settings=settings,
                run=history[-1],
                history=history,
                pillow_status=pillow_status,
            )
            if output is None:
                raise SystemExit(1)
            emit_output(settings, output)
            raise SystemExit(0)
        if value in {"s", "settings"}:
            new_settings, _changed = walk_settings(settings, history)
            settings.clear()
            settings.update(new_settings)
            write_log(settings, history)
            continue
        if value in {CONTINUE_MODE_NUMBER, "c", "continue", "resume"}:
            continue_run = ask_continue_run(settings, history)
            if continue_run is not None:
                return continue_run.mode, None, continue_run
            continue
        if value in {"h", "history"}:
            picked_mode, picked_run = pick_mode_history(history)
            if picked_mode is not None:
                template = picked_run
                settings["mode"] = picked_mode
                return picked_mode, template, None
            continue
        mode = resolve_mode(value)
        if mode is not None:
            settings["mode"] = mode
            return mode, template, None
        print(f"Choose 1/new panel, {CONTINUE_MODE_NUMBER}/continue, or r / s / h.")


def ask_layer(
    default: str, default_label: str = "default", previous: list[str] | None = None
) -> str:
    """Ask which parallax layer recipe to use for this run.

    The user can choose by number or by name. The caller supplies the default
    (the reused template's layer, the last run's layer, or MIDDLE GROUND) and
    a label that explains where that default came from. Previous layer values
    from RUN HISTORY are available through h when provided.
    """
    previous = previous or []
    print("Layer Recipes:")
    for index, name in enumerate(LAYER_RECIPES, start=1):
        print(f"  {index}. {name}")
    while True:
        answer = prompt_block(
            "layer 1-5",
            [(default_label, default)],
            format_prompt_controls(history=True, typed="type number/name"),
        )
        if answer == "":
            return default
        if handle_navigation_command(answer, allow_back=True):
            continue
        if answer.lower() == "h":
            selected = pick_previous_value(previous, width=30)
            if selected is not None:
                return selected
            continue
        if is_int(answer):
            index = int(answer)
            if 1 <= index <= len(LAYER_RECIPES):
                return list(LAYER_RECIPES.keys())[index - 1]
        value = answer.upper()
        if value in LAYER_RECIPES:
            return value
        print("Choose a layer number from 1 to 5, or type a layer name.")


def ask_run(
    settings: OrderedDict[str, str],
    history: list[HistoryEntry],
    pillow_status: PillowStatus | None = None,
) -> HistoryEntry:
    """Run the nine-step interview with GoBack rewind and SKY's hidden-matte step skipped.

    Defaults come from the reused template run when the user picked one with
    the h command, otherwise from the previous run and the current settings.
    The final world and mood answers are written back to settings so they stay
    the project-level defaults for the next run.
    """
    world_history = field_history(history, "world")
    mood_history = field_history(history, "mood")
    panels_history = field_history(history, "panels_planned")
    panel_number_history = field_history(history, "panel_number")
    answers: dict[str, object] = {}
    template: HistoryEntry | None = None
    last: HistoryEntry | None = history[-1] if history else None
    step = 0
    step_count = 9

    while step < step_count:
        try:
            if step == 0:
                mode, template, continue_run = ask_mode(settings, history, pillow_status)
                if continue_run is not None:
                    return continue_run
                answers["mode"] = mode
                last = template or (history[-1] if history else None)
                for key in (
                    "layer",
                    "world",
                    "mood",
                    "must_contain",
                    "nice_to_have",
                    "panels_planned",
                    "panel_number",
                    "matte",
                ):
                    answers.pop(key, None)
            elif step == 1:
                if "layer" in answers:
                    layer_default = str(answers["layer"])
                    layer_label = "current answer"
                else:
                    layer_default = last.layer if last else DEFAULT_LAYER
                    layer_label = "previous" if last else "default"
                previous_layer_answer = answers.get("layer")
                selected_layer = ask_layer(
                    layer_default,
                    layer_label,
                    field_history(history, "layer"),
                )
                if previous_layer_answer is not None and selected_layer != previous_layer_answer:
                    for key in ("matte", "must_contain", "nice_to_have"):
                        answers.pop(key, None)
                answers["layer"] = selected_layer
            elif step == 2:
                if str(answers["layer"]) == "SKY":
                    answers.pop("matte", None)
                else:
                    matte_default = str(answers.get("matte", settings["matte"]))
                    answers["matte"] = ask_matte_or_alpha(matte_default, allow_back=True)
            elif step == 3:
                if "world" in answers:
                    world_default = str(answers["world"])
                    world_label = "current answer"
                else:
                    world_default = template.world if template else settings["world"]
                    world_label = (
                        "previous"
                        if template
                        else default_source_label(
                            world_default, world_history, "current setting"
                        )
                    )
                answers["world"] = prompt_text_with_history(
                    "world",
                    world_default,
                    world_history,
                    world_label,
                    DEFAULT_SETTINGS["world"],
                )
            elif step == 4:
                if "mood" in answers:
                    mood_default = str(answers["mood"])
                    mood_label = "current answer"
                else:
                    mood_default = template.mood if template else settings["mood"]
                    mood_label = (
                        "previous"
                        if template
                        else default_source_label(
                            mood_default, mood_history, "current setting"
                        )
                    )
                answers["mood"] = prompt_text_with_history(
                    "mood",
                    mood_default,
                    mood_history,
                    mood_label,
                    DEFAULT_SETTINGS["mood"],
                )
            elif step == 5:
                selected_layer = str(answers["layer"])
                must_history = field_history_for_layer(
                    history, "must_contain", selected_layer
                )
                if selected_layer == "SKY":
                    sky_must_history = sky_compatible_history(must_history)
                    must_default, must_label = sky_detail_default(
                        answers.get("must_contain"),
                        template.must_contain
                        if template and template.layer == selected_layer
                        else None,
                        sky_must_history,
                    )
                    answers["must_contain"] = prompt_text_with_history(
                        "sky/atmosphere must-have details",
                        must_default,
                        sky_must_history,
                        must_label,
                        "leave blank if none",
                        example_label="guidance",
                    )
                else:
                    must_default, must_label = layer_detail_default(
                        answers.get("must_contain"),
                        template,
                        selected_layer,
                        "must_contain",
                        must_history,
                        DEFAULT_MUST_CONTAIN,
                    )
                    answers["must_contain"] = prompt_text_with_history(
                        "must_contain",
                        must_default,
                        must_history,
                        must_label,
                        DEFAULT_MUST_CONTAIN,
                    )
            elif step == 6:
                selected_layer = str(answers["layer"])
                nice_history = field_history_for_layer(
                    history, "nice_to_have", selected_layer
                )
                if selected_layer == "SKY":
                    sky_nice_history = sky_compatible_history(nice_history)
                    nice_default, nice_label = sky_detail_default(
                        answers.get("nice_to_have"),
                        template.nice_to_have
                        if template and template.layer == selected_layer
                        else None,
                        sky_nice_history,
                    )
                    answers["nice_to_have"] = prompt_text_with_history(
                        "optional sky/atmosphere details",
                        nice_default,
                        sky_nice_history,
                        nice_label,
                        "leave blank if none",
                        example_label="guidance",
                    )
                else:
                    nice_default, nice_label = layer_detail_default(
                        answers.get("nice_to_have"),
                        template,
                        selected_layer,
                        "nice_to_have",
                        nice_history,
                        DEFAULT_NICE_TO_HAVE,
                    )
                    answers["nice_to_have"] = prompt_text_with_history(
                        "nice_to_have",
                        nice_default,
                        nice_history,
                        nice_label,
                        DEFAULT_NICE_TO_HAVE,
                    )
            elif step == 7:
                if "panels_planned" in answers:
                    panels_default: int | str = int(answers["panels_planned"])
                    panels_label = "current answer"
                else:
                    panels_default = (
                        template.panels_planned if template else DEFAULT_PANELS_PLANNED
                    )
                    panels_label = "previous" if template else None
                answers["panels_planned"] = prompt_int(
                    "How many panels do you plan to prompt for this specific layer?",
                    panels_default,
                    minimum=1,
                    default_label=panels_label,
                    previous=panels_history,
                    allow_back=True,
                )
                if "panel_number" in answers and int(answers["panel_number"]) > int(answers["panels_planned"]):
                    answers.pop("panel_number", None)
            elif step == 8:
                panels_planned_value = int(answers["panels_planned"])
                if panels_planned_value == 1:
                    answers["panel_number"] = 1
                else:
                    if "panel_number" in answers:
                        panel_default: int | str = int(answers["panel_number"])
                        panel_label = "current answer"
                    elif template and template.panel_number:
                        panel_default = min(template.panel_number, panels_planned_value)
                        panel_label = "previous"
                    elif last and last.panel_number:
                        panel_default = min(last.panel_number, panels_planned_value)
                        panel_label = "previous"
                    else:
                        panel_default = min(DEFAULT_PANEL_NUMBER, panels_planned_value)
                        panel_label = None
                    answers["panel_number"] = prompt_int(
                        "panel_number",
                        panel_default,
                        minimum=1,
                        maximum=panels_planned_value,
                        default_label=panel_label,
                        previous=panel_number_history,
                        allow_back=True,
                    )
        except GoBack:
            if step == 0:
                print("Already at the first question; there is nowhere to go back.")
            elif step == 3 and str(answers.get("layer")) == "SKY":
                # SKY never enters matte step 2, so rewind directly to its preceding layer step.
                step = 1
            else:
                step -= 1
            continue
        step += 1

    mode = str(answers["mode"])
    layer = str(answers["layer"])
    world = str(answers["world"])
    mood = str(answers["mood"])
    must_contain = str(answers["must_contain"])
    nice_to_have = str(answers["nice_to_have"])
    panels_planned = int(answers["panels_planned"])
    panel_number = int(answers["panel_number"])
    settings["world"] = world
    settings["mood"] = mood
    if layer != "SKY" and "matte" in answers:
        settings["matte"] = str(answers["matte"])

    print(
        "using: "
        f"{settings['art_style']} | {settings['palette']} | matte {settings['matte']} | "
        f"canvas {settings['canvas']}→{settings['crop_target']} | "
        f"light {settings['light']} | groundline {settings['groundline_pct']}%"
    )
    print(
        f"output: {settings['output_folder']} | clipboard {settings['copy_to_clipboard']} | "
        f"backup {settings['backup_mode']} → {settings['backup_folder']}"
    )

    return HistoryEntry(
        timestamp=datetime.now().strftime("%Y-%m-%d %H:%M"),
        mode=mode,
        layer=layer,
        world=world,
        mood=mood,
        must_contain=must_contain,
        nice_to_have=nice_to_have,
        panels_planned=panels_planned,
        panel_number=panel_number,
    )

__all__ = tuple(name for name in globals() if not name.startswith("__"))
