"""Bounded parallax prompt functions."""

from __future__ import annotations

from .log import (
    UserQuit,
    clean_for_log,
    handle_navigation_command,
    is_back_command,
    is_int,
    is_quit_command,
)
from parallax_prompt_support import (
    SKY_FORBIDDEN_DETAIL_WORDS,
    re,
    HistoryEntry,
)
def truncate(value: str, width: int) -> str:
    """Shorten display text to a fixed width with an ellipsis."""
    if width <= 0:
        return ""
    return value if len(value) <= width else value[: width - 1] + "…"


def prompt_block(
    prompt: str,
    hints: list[tuple[str, str]],
    controls: str,
) -> str:
    """Print a readable multi-line question and return the raw answer."""
    print()
    print(prompt)
    for label, value in hints:
        print(f"  {label}: {truncate(value, 70)}")
    print(f"  controls: {controls}")
    return input("> ").strip()


def prompt_text(prompt: str, default: str, allow_back: bool = False) -> str:
    """Ask a text question and return either the answer or the default.

    Pressing Enter accepts the shown default. Non-default answers are cleaned
    before they can be saved to the log. q quits; b goes back when the caller
    allows it.
    """
    answer = prompt_block(
        prompt,
        [("default", default)],
        format_prompt_controls(allow_back=allow_back),
    )
    if handle_navigation_command(answer, allow_back):
        return prompt_text(prompt, default, allow_back=allow_back)
    return default if answer == "" else clean_for_log(answer)


def format_prompt_controls(
    history: bool = False,
    typed: str = "type new value",
    allow_back: bool = True,
    allow_quit: bool = True,
    extra: tuple[str, ...] = (),
) -> str:
    """Build the parenthesized control hint shown after prompt defaults.

    The hint keeps Enter and h behavior visible at the exact question where the
    user needs it, instead of relying on a separate instruction line.
    """
    controls = ["Enter=keep"]
    if history:
        controls.append("h=history")
    if allow_back:
        controls.append("b=back")
    if allow_quit:
        controls.append("q=quit")
    controls.extend(extra)
    if typed:
        controls.append(typed)
    return " | ".join(controls)


def default_source_label(
    default: str, previous_values: list[str], fallback_label: str
) -> str:
    """Choose a display label for a default value.

    If the current default matches the newest history value, it is shown as a
    previous value. Otherwise the caller's fallback label, such as current
    setting or example, is used.
    """
    if previous_values and default == previous_values[0]:
        return "previous"
    return fallback_label


def field_history(history: list[HistoryEntry], attribute: str) -> list[str]:
    """Collect distinct previous values of one history field, newest first.

    Feeds the h control at descriptor questions; capped at 9 entries so a
    single keypress selects any of them.
    """
    values: list[str] = []
    for entry in reversed(history):
        value = str(getattr(entry, attribute)).strip()
        if value and value not in values:
            values.append(value)
        if len(values) == 9:
            break
    return values


def field_history_for_layer(
    history: list[HistoryEntry], attribute: str, layer: str
) -> list[str]:
    """Collect distinct previous field values only for one layer type.

    Layer-specific detail fields should not cross-pollinate. For example, a
    SKY atmosphere detail should not become the default for FAR BACKGROUND.
    """
    values: list[str] = []
    for entry in reversed(history):
        if entry.layer != layer:
            continue
        value = str(getattr(entry, attribute)).strip()
        if value and value not in values:
            values.append(value)
        if len(values) == 9:
            break
    return values


def layer_detail_default(
    current_answer: object | None,
    template: HistoryEntry | None,
    layer: str,
    attribute: str,
    previous_values: list[str],
    fallback: str,
) -> tuple[str, str]:
    """Choose a same-layer default and display label for must/nice fields."""
    if current_answer is not None:
        return str(current_answer), "current answer"
    if template and template.layer == layer:
        value = str(getattr(template, attribute)).strip()
        if value:
            return value, "previous"
    if previous_values:
        return previous_values[0], "previous"
    return fallback, "example"


def is_sky_compatible_detail(value: str) -> bool:
    """Return True when text can safely be used as a SKY detail.

    SKY prompts must not inherit old must/nice values for trees, tech, terrain,
    foliage, or other non-sky content. The check is intentionally conservative:
    if any blocked word appears, the detail is treated as cross-layer pollution.
    """
    words = {match.group(0).lower() for match in re.finditer(r"[A-Za-z0-9]+", value)}
    if not words:
        return False
    return not words.intersection(SKY_FORBIDDEN_DETAIL_WORDS)


def sky_compatible_history(values: list[str]) -> list[str]:
    """Filter a newest-first history list down to SKY-safe detail values."""
    return [value for value in values if is_sky_compatible_detail(value)]


def sky_detail_default(
    current_answer: object | None,
    template_value: str | None,
    previous_values: list[str],
) -> tuple[str, str]:
    """Choose the default value and label for a SKY detail question.

    Current answers win when the user goes back and forward. Reused templates
    and history values are used only when they pass the SKY compatibility check;
    otherwise the default is blank so old non-sky prompt history does not leak
    into a sky-only prompt.
    """
    if current_answer is not None:
        return str(current_answer), "current answer"
    if template_value and is_sky_compatible_detail(template_value):
        return template_value, "previous"
    for value in previous_values:
        if is_sky_compatible_detail(value):
            return value, "previous"
    return "", "default"


def pick_previous_value(previous: list[str], width: int = 70) -> str | None:
    """Let the user pick one full value from a display-truncated history list.

    The list is shown newest-first. Display values may be shortened for the
    terminal, but the returned value is always the full stored string.
    """
    if not previous:
        print("No previous entries recorded for this field.")
        return None
    print("previous entries:")
    for index, value in enumerate(previous, start=1):
        print(f"  {index}. {truncate(value, width)}")
    while True:
        print(f"  controls: Enter=back | q=quit | type number 1-{len(previous)}")
        choice = input("> ").strip()
        if choice == "":
            return None
        if is_quit_command(choice):
            raise UserQuit()
        if is_back_command(choice):
            return None
        if is_int(choice):
            index = int(choice)
            if 1 <= index <= len(previous):
                return previous[index - 1]
        print(f"Enter a number from 1 to {len(previous)}, or press Enter to go back.")


def prompt_text_with_history(
    prompt: str,
    default: str,
    previous: list[str],
    default_label: str = "default",
    example: str | None = None,
    example_label: str = "example",
    allow_back: bool = True,
) -> str:
    """Ask a text question with Enter, h-for-history, and free-typing paths.

    Enter accepts the shown default; h lists this field's distinct previous
    entries to pick by number (Enter backs out); anything else is cleaned and
    used as the new value. The display labels describe where defaults and
    examples came from without changing the accepted value. Trade-off: a
    literal value of just "h" cannot be typed at these questions, which is not
    a realistic descriptor value.
    """
    while True:
        hints = [(default_label, default)]
        # Preserve the baseline example when the default came from history, even if text matches.
        if example is not None and (example != default or default_label == "previous"):
            hints.append((example_label, example))
        answer = prompt_block(
            prompt,
            hints,
            format_prompt_controls(history=True, allow_back=allow_back),
        )
        if answer == "":
            return default
        if handle_navigation_command(answer, allow_back):
            continue
        if answer.lower() != "h":
            return clean_for_log(answer)
        selected = pick_previous_value(previous)
        if selected is not None:
            return selected
        # Enter backs out of history selection and re-asks the question


def prompt_int(
    prompt: str,
    default: int | str,
    minimum: int = 1,
    maximum: int | None = None,
    default_label: str | None = None,
    previous: list[str] | None = None,
    allow_back: bool = False,
) -> int:
    """Ask for an integer until the answer is inside the allowed range.

    The default is used when the user presses Enter. The optional maximum lets
    callers restrict values like percentages to 0 through 100. The optional
    default_label makes reused defaults clearer in terminal prompts. When
    previous values are provided, h opens the same history picker used by text
    prompts.
    """
    default_text = str(default)
    while True:
        answer = prompt_block(
            prompt,
            [(default_label or "default", default_text)],
            format_prompt_controls(
                history=previous is not None,
                typed="type number",
                allow_back=allow_back,
            ),
        )
        if answer == "":
            value = default_text
        elif handle_navigation_command(answer, allow_back):
            continue
        elif previous is not None and answer.lower() == "h":
            selected = pick_previous_value(previous)
            if selected is None:
                continue
            value = selected
        else:
            value = answer
        if is_int(value):
            number = int(value)
            if number >= minimum and (maximum is None or number <= maximum):
                return number
        if maximum is None:
            print(f"Enter an integer {minimum} or greater.")
        else:
            print(f"Enter an integer from {minimum} to {maximum}.")


def ask_yes_no(prompt: str, default: str = "n", allow_back: bool = False) -> bool:
    """Ask a yes/no question and return True for yes or False for no."""
    default = default.lower()
    while True:
        answer = prompt_block(
            prompt,
            [("default", default)],
            format_prompt_controls(
                typed="type y or n",
                allow_back=allow_back,
            ),
        ).lower()
        if handle_navigation_command(answer, allow_back):
            continue
        value = default if answer == "" else answer
        if value in {"y", "yes"}:
            return True
        if value in {"n", "no"}:
            return False
        print("Enter y or n.")



__all__ = tuple(name for name in globals() if not name.startswith("__"))
