"""Bounded parallax prompt functions."""

from __future__ import annotations

from parallax_prompt_support import (
    BACKUP_MODES,
    DEFAULT_SETTINGS,
    HISTORY_MARKER,
    HISTORY_METADATA_KEYS,
    HistoryEntry,
    LAYER_RECIPES,
    LEGACY_MODES,
    LOG_PATH,
    OrderedDict,
    PASS_TYPES,
    SETTINGS_MARKER,
    SETTING_KEYS,
    START_MODES,
    os,
    re,
)
def normalize_spaces(value: str) -> str:
    """Collapse any run of whitespace into single spaces.

    This keeps user-entered values neat when they are saved to the log or
    inserted into generated prompts.
    """
    return " ".join(value.split())


def clean_for_log(value: str) -> str:
    """Make a user-entered value safe for the simple pipe-delimited log format.

    The function preserves the meaning of the user's text while removing
    characters that would confuse history parsing or prompt placeholder checks.
    """
    # " | " is the history-line field separator; [ ] would read as unresolved
    # placeholders in the finished prompt, so both are neutralized at entry.
    return (
        normalize_spaces(value)
        .replace(" | ", " / ")
        .replace("[", "(")
        .replace("]", ")")
    )


def read_log() -> tuple[OrderedDict[str, str], list[HistoryEntry], list[str], bool]:
    """Read settings and history from the sibling log file.

    Returns settings, history entries, a list of recoverable issues, and a
    boolean that tells the caller whether this is the first run with no log yet.
    """
    settings = OrderedDict(DEFAULT_SETTINGS)
    history: list[HistoryEntry] = []
    issues: list[str] = []

    if not LOG_PATH.exists():
        return settings, history, issues, True

    try:
        lines = LOG_PATH.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        issues.append(f"could not read log ({exc}); using built-in defaults")
        return settings, history, issues, False

    zone = None
    seen_settings: set[str] = set()
    for line_number, raw_line in enumerate(lines, start=1):
        line = raw_line.strip()
        if line == SETTINGS_MARKER:
            zone = "settings"
            continue
        if line == HISTORY_MARKER:
            zone = "history"
            continue
        if not line or line.startswith("#"):
            continue

        if zone == "settings":
            if "=" not in raw_line:
                issues.append(f"line {line_number} ignored")
                continue
            key, value = raw_line.split("=", 1)
            key = key.strip()
            value = value.strip()
            if key not in DEFAULT_SETTINGS:
                issues.append(f"unknown setting on line {line_number} ignored")
                continue
            if key == "mode" and value not in START_MODES:
                settings[key] = DEFAULT_SETTINGS[key]
                issues.append(f"mode on line {line_number} reset to default")
                seen_settings.add(key)
                continue
            if key == "groundline_pct" and not is_int(value):
                issues.append(f"groundline_pct on line {line_number} reset to default")
                seen_settings.add(key)
                continue
            if key == "copy_to_clipboard" and not is_yes_no(value):
                issues.append(f"copy_to_clipboard on line {line_number} reset to default")
                seen_settings.add(key)
                continue
            if key == "backup_mode" and value not in BACKUP_MODES:
                issues.append(f"backup_mode on line {line_number} reset to default")
                seen_settings.add(key)
                continue
            if not value:
                issues.append(f"{key} on line {line_number} reset to default")
                seen_settings.add(key)
                continue
            settings[key] = value
            seen_settings.add(key)
        elif zone == "history":
            parsed = parse_history_line(raw_line, issues=issues, line_number=line_number)
            if parsed is None:
                issues.append(f"history line {line_number} ignored")
            else:
                # lines written before world/mood tracking reuse the current
                # settings values as a silent best-effort backfill
                if not parsed.world:
                    parsed.world = settings["world"]
                if not parsed.mood:
                    parsed.mood = settings["mood"]
                if parsed.panel_number < 1:
                    # Legacy rows lack chain metadata, so parsed-row order is the best available estimate.
                    parsed.panel_number = min(len(history) + 1, parsed.panels_planned)
                history.append(parsed)
        else:
            issues.append(f"line {line_number} outside a known zone ignored")

    for key in SETTING_KEYS:
        if key not in seen_settings:
            issues.append(f"{key} missing; using built-in default")

    return settings, history, issues, False


def parse_history_line(
    line: str, issues: list[str] | None = None, line_number: int | None = None
) -> HistoryEntry | None:
    """Convert one RUN HISTORY text line into a HistoryEntry object.

    If the line does not match the expected format, None is returned so the
    caller can skip the bad line without crashing the script. Lines written
    before world/mood tracking (without world= and mood= fields) are still
    accepted; their world and mood come back empty and read_log backfills
    them from the current settings.
    """
    match = re.match(r"^\[(?P<timestamp>[^\]]+)\]\s+(?P<body>.+)$", line.strip())
    if not match:
        return None

    values: dict[str, str] = {}
    for part in match.group("body").split(" | "):
        if "=" not in part:
            return None
        key, value = part.split("=", 1)
        values[key.strip()] = value.strip()

    full_required = {"mode", "layer", "world", "mood", "must", "nice", "panels_planned"}
    legacy_required = {"mode", "layer", "must", "nice", "panels_planned"}
    required = full_required if full_required <= set(values) else legacy_required
    if not required <= set(values):
        return None
    optional = set(HISTORY_METADATA_KEYS) | {"panel_number"}
    unknown = set(values) - full_required - legacy_required - optional
    if unknown and issues is not None:
        location = f" on line {line_number}" if line_number is not None else ""
        issues.append(
            f"unknown history metadata{location} ignored: {', '.join(sorted(unknown))}"
        )
    if values["mode"] not in LEGACY_MODES:
        return None
    if values["layer"] not in LAYER_RECIPES:
        return None
    if not is_int(values["panels_planned"]):
        return None

    panels_planned = int(values["panels_planned"])
    if panels_planned < 1:
        return None
    panel_number = 0
    if "panel_number" in values:
        if not is_int(values["panel_number"]):
            return None
        panel_number = int(values["panel_number"])
        if panel_number < 1 or panel_number > panels_planned:
            return None
    pass_type = values.get("pass", "")
    if pass_type and pass_type not in PASS_TYPES:
        if issues is not None:
            location = f" on line {line_number}" if line_number is not None else ""
            issues.append(f"history pass metadata{location} ignored")
        pass_type = ""

    return HistoryEntry(
        timestamp=match.group("timestamp"),
        mode=values["mode"],
        layer=values["layer"],
        world=values.get("world", ""),
        mood=values.get("mood", ""),
        must_contain=values["must"],
        nice_to_have=values["nice"],
        panels_planned=panels_planned,
        panel_number=panel_number,
        session_id=values.get("session", ""),
        root_id=values.get("root", ""),
        parent_id=values.get("parent", ""),
        pass_type=pass_type,
        review=values.get("review", ""),
        overrides=values.get("overrides", ""),
    )


def write_log(settings: OrderedDict[str, str], history: list[HistoryEntry]) -> None:
    """Write the full log file atomically.

    The script writes to a temporary file first, then replaces the real log, so
    an interrupted write is less likely to leave a broken log behind.
    """
    lines = [SETTINGS_MARKER]
    for key in SETTING_KEYS:
        lines.append(f"{key} = {settings[key]}")
    lines.append(HISTORY_MARKER)
    for entry in history:
        lines.append(format_history_entry(entry))
    content = "\n".join(lines) + "\n"

    tmp_path = LOG_PATH.with_name(LOG_PATH.name + ".tmp")
    try:
        tmp_path.write_text(content, encoding="utf-8", newline="\n")
        os.replace(tmp_path, LOG_PATH)
    except OSError:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def format_history_entry(entry: HistoryEntry) -> str:
    """Format one HistoryEntry as the human-readable RUN HISTORY log line."""
    line = (
        f"[{entry.timestamp}] mode={entry.mode} | layer={entry.layer} | "
        f"world={entry.world} | mood={entry.mood} | "
        f"must={entry.must_contain} | nice={entry.nice_to_have} | "
        f"panels_planned={entry.panels_planned} | panel_number={entry.panel_number}"
    )
    metadata = (
        ("session", entry.session_id),
        ("root", entry.root_id),
        ("parent", entry.parent_id),
        ("pass", entry.pass_type),
        ("review", entry.review),
        ("overrides", entry.overrides),
    )
    for key, value in metadata:
        if value:
            line += f" | {key}={value}"
    return line


def is_int(value: str) -> bool:
    """Return True when a string can be converted to an integer."""
    try:
        int(value)
    except ValueError:
        return False
    return True


def is_yes_no(value: str) -> bool:
    """Return True when text is one of the accepted yes/no setting values."""
    return value.strip().lower() in {
        "yes",
        "y",
        "no",
        "n",
        "true",
        "false",
        "1",
        "0",
        "on",
        "off",
    }


def is_enabled(value: str) -> bool:
    """Interpret a yes/no style setting as a Python boolean."""
    return value.strip().lower() in {"yes", "y", "true", "1", "on"}


BACK_COMMANDS = {"b", "back"}
QUIT_COMMANDS = {"q", "quit", "exit"}


class GoBack(Exception):
    """Signal that the user wants to return to the previous question."""


class UserQuit(Exception):
    """Signal that the user wants to quit without continuing the run."""


def is_back_command(value: str) -> bool:
    """Return True when the user typed a recognized back command."""
    return value.strip().lower() in BACK_COMMANDS


def is_quit_command(value: str) -> bool:
    """Return True when the user typed a recognized quit command."""
    return value.strip().lower() in QUIT_COMMANDS


def handle_navigation_command(answer: str, allow_back: bool) -> bool:
    """Handle q/quit and b/back commands before normal answer parsing.

    Returns True when the answer was a navigation command that was handled
    locally. Otherwise returns False so the caller can parse the answer.
    """
    if is_quit_command(answer):
        raise UserQuit()
    if is_back_command(answer):
        if allow_back:
            raise GoBack()
        print("Already at the first question; there is nowhere to go back.")
        return True
    return False



__all__ = tuple(name for name in globals() if not name.startswith("__"))
