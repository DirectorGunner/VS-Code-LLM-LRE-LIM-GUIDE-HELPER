"""Bounded parallax prompt functions."""

from __future__ import annotations

from .log import (
    UserQuit,
    is_back_command,
    is_int,
    is_quit_command,
)
from .prompting import (
    truncate,
)
from parallax_prompt_support import (
    CONTINUE_MODE_NUMBER,
    ContinueSession,
    LAYER_RECIPES,
    MODE_DESCRIPTIONS,
    MODE_KEYS,
    Path,
    START_MODES,
    hashlib,
    re,
    replace,
    secrets,
    HistoryEntry,
    OrderedDict,
)
def resolve_mode(answer: str) -> str | None:
    """Translate a mode answer (digit, short key, or full name) into a mode."""
    if answer in START_MODES:
        return answer
    if answer in MODE_KEYS:
        return MODE_KEYS[answer]
    if is_int(answer):
        index = int(answer)
        if 1 <= index <= len(START_MODES):
            return START_MODES[index - 1]
    return None


def print_mode_menu() -> None:
    """Show the numbered mode menu with short keys and one-line descriptions."""
    print("modes:")
    for index, (key, mode_name) in enumerate(MODE_KEYS.items(), start=1):
        print(f"  {index} / {key:<2} - {mode_name}: {MODE_DESCRIPTIONS[mode_name]}")
    print(f"  {CONTINUE_MODE_NUMBER} / c  - continue/resume: continue an existing panel session")
    print("commands: r = reprint last prompt | s = settings | h = history options")


def effective_entry_id(entry: HistoryEntry, index: int) -> str:
    """Return a stable ID for a history entry, including legacy log lines."""
    if entry.session_id:
        return entry.session_id
    identity = "|".join(
        (
            str(index),
            entry.timestamp,
            entry.mode,
            entry.layer,
            entry.world,
            entry.mood,
            entry.must_contain,
            entry.nice_to_have,
            str(entry.panels_planned),
            str(entry.panel_number),
        )
    )
    return "legacy" + hashlib.sha1(identity.encode("utf-8")).hexdigest()[:8]


def known_history_ids(history: list[HistoryEntry]) -> set[str]:
    """Collect explicit and derived history IDs that new sessions must avoid."""
    known: set[str] = set()
    for index, entry in enumerate(history):
        for value in (
            effective_entry_id(entry, index),
            entry.session_id,
            entry.root_id,
            entry.parent_id,
        ):
            if value:
                known.add(value)
    return known


def generate_session_id(history: list[HistoryEntry]) -> str:
    """Create a collision-checked 8-hex-character session ID."""
    known = known_history_ids(history)
    while True:
        candidate = secrets.token_hex(4)
        if candidate not in known:
            return candidate


def next_layer_after(layer: str) -> str | None:
    """Return the next Layer Recipe name after the given layer, if one exists."""
    layers = list(LAYER_RECIPES)
    if layer not in layers:
        return None
    next_index = layers.index(layer) + 1
    if next_index >= len(layers):
        return None
    return layers[next_index]


def next_continue_mode(entry: HistoryEntry) -> str:
    """Choose the default continue direction from the latest history entry."""
    if entry.mode in {"extend right", "extend left"}:
        return entry.mode
    return "extend right"


def legacy_asset_filenames(run: HistoryEntry) -> list[str]:
    """Return older image filenames that may already exist for a history entry."""
    from .artifacts import filename_date, filename_stamp, first_slug_word, layer_slug

    number = run.panel_number
    world_word = first_slug_word(run.world, skip_stopwords=True, fallback="world")
    mood_word = first_slug_word(run.mood, fallback="mood")
    layer = layer_slug(run.layer)
    stamp = filename_stamp(run.timestamp)
    date = filename_date(run.timestamp)
    return [
        (
            f"{world_word}-{mood_word}_{layer}_panel_{number:02d}-of-"
            f"{run.panels_planned:02d}-{stamp}.png"
        ),
        (
            f"{world_word}-{mood_word}_{layer}_panel{number:02d}-of-"
            f"{run.panels_planned:02d}_{date}.png"
        ),
        (
            f"{world_word}-{mood_word}-panel_{number:02d}-of-"
            f"{run.panels_planned:02d}-{stamp}.png"
        ),
        f"{world_word}-{mood_word}-panel_{number:02d}.png",
        f"panel_{number:02d}.png",
    ]


def asset_filename_stems(
    run: HistoryEntry, panel_number: int | None = None
) -> list[str]:
    """Return current and legacy image filename stems for one panel identity."""
    from .artifacts import asset_filename

    target_run = (
        replace(run, panel_number=panel_number) if panel_number is not None else run
    )
    filenames = [asset_filename(target_run), *legacy_asset_filenames(target_run)]
    stems: list[str] = []
    seen: set[str] = set()
    for filename in filenames:
        stem = Path(filename).stem
        key = stem.lower()
        if key not in seen:
            stems.append(stem)
            seen.add(key)
    return stems


def asset_family_version(filename: str, stem: str) -> int | None:
    """Return 1 for the canonical PNG, N for a case-insensitive ``-vNN`` member, or None."""
    if filename.lower() == f"{stem}.png".lower():
        return 1
    match = re.fullmatch(rf"{re.escape(stem)}-v(\d{{2,}})\.png", filename, re.IGNORECASE)
    if match:
        return int(match.group(1))
    return None


def image_family_paths(
    settings: OrderedDict[str, str],
    run: HistoryEntry,
    panel_number: int | None = None,
    include_legacy: bool = True,
) -> list[Path]:
    """Return exact and versioned image paths for one panel filename family."""
    from .artifacts import absolute_artifact_folder

    folder = absolute_artifact_folder(settings["output_folder"])
    stems = asset_filename_stems(run, panel_number)
    if not include_legacy:
        stems = stems[:1]

    paths: list[Path] = []
    seen: set[str] = set()

    def add(path: Path) -> None:
        """Append one path once using a case-insensitive identity key."""
        key = str(path).lower()
        if key not in seen:
            paths.append(path)
            seen.add(key)

    for stem in stems:
        add(folder / f"{stem}.png")
        try:
            if folder.is_dir():
                for candidate in folder.glob(f"{stem}-v*.png"):
                    if asset_family_version(candidate.name, stem) is not None:
                        add(candidate)
        except OSError:
            continue

    return paths


def accepted_output_paths(settings: OrderedDict[str, str], run: HistoryEntry) -> list[Path]:
    """Return current, versioned, and legacy paths that can prove acceptance."""
    return image_family_paths(settings, run, include_legacy=True)


def accepted_output_path(
    settings: OrderedDict[str, str], run: HistoryEntry
) -> Path | None:
    """Return the newest non-empty saved image path for an accepted panel."""
    candidates: list[tuple[float, int, str, Path]] = []
    for path in accepted_output_paths(settings, run):
        try:
            if path.is_file() and path.stat().st_size > 0:
                version_match = re.search(r"-v(\d{2,})\.png$", path.name, re.IGNORECASE)
                version = int(version_match.group(1)) if version_match else 1
                candidates.append((path.stat().st_mtime, version, path.name.lower(), path))
        except OSError:
            continue
    if candidates:
        return max(candidates, key=lambda item: (item[0], item[1], item[2]))[3]
    return None


def accepted_output_exists(settings: OrderedDict[str, str], run: HistoryEntry) -> bool:
    """Return True when a history entry has a non-empty saved image output."""
    return accepted_output_path(settings, run) is not None


def reference_panel_entries(
    settings: OrderedDict[str, str],
    history: list[HistoryEntry],
    run: HistoryEntry,
) -> list[tuple[HistoryEntry, Path]]:
    """Return accepted same-root, same-layer panels needed as references."""
    target_root = run.root_id
    if not target_root:
        raise RuntimeError(
            "extend prompt requires a logged continue root id; start from a new "
            "panel generated by the current script before continuing"
        )

    by_panel: dict[int, tuple[int, HistoryEntry, Path]] = {}
    for index, entry in enumerate(history):
        if entry.root_id != target_root:
            continue
        if entry.layer != run.layer:
            continue
        if entry.panel_number >= run.panel_number:
            continue
        path = accepted_output_path(settings, entry)
        if path is None:
            continue
        by_panel[entry.panel_number] = (index, entry, path)

    return [
        (entry, path)
        for _panel_number, (_index, entry, path) in sorted(by_panel.items())
    ]


def reference_panels_section(
    settings: OrderedDict[str, str],
    history: list[HistoryEntry],
    run: HistoryEntry,
) -> str:
    """Build the REFERENCE PANELS section required for extend prompts."""
    references = reference_panel_entries(settings, history, run)
    if not references:
        raise RuntimeError(
            "extend prompt needs at least one accepted same-layer reference image"
        )

    immediate_entry, immediate_path = references[-1]
    lines = [
        "REFERENCE PANELS",
        "- Load these verified accepted panel image files as visual references before generation.",
    ]
    for entry, path in references:
        lines.append(f"- Panel {entry.panel_number}: {path}")
    lines.append(
        f"- Immediate seam reference: panel {immediate_entry.panel_number}: {immediate_path}"
    )
    return "\n".join(lines)


def find_continue_sessions(
    settings: OrderedDict[str, str], history: list[HistoryEntry]
) -> list[ContinueSession]:
    """Build newest-first chains, classifying ambiguous, pending, active, and layer-complete state.

    Empty roots are excluded, duplicate session ids make a chain ambiguous, and next mode/layer/panel
    values derive from the latest accepted output or the still-pending prompt.
    """
    session_counts: dict[str, int] = {}
    for entry in history:
        if entry.session_id:
            session_counts[entry.session_id] = session_counts.get(entry.session_id, 0) + 1
    duplicate_ids = {
        session_id for session_id, count in session_counts.items() if count > 1
    }

    chains: dict[str, list[tuple[int, HistoryEntry]]] = {}
    for index, entry in enumerate(history):
        root_id = entry.root_id
        if not root_id:
            continue
        chains.setdefault(root_id, []).append((index, entry))

    sessions: list[ContinueSession] = []
    for root_id, entries in chains.items():
        latest_index, latest = max(entries, key=lambda item: item[0])
        accepted_entries = [
            (index, entry)
            for index, entry in entries
            if accepted_output_exists(settings, entry)
        ]
        if accepted_entries:
            accepted_index, accepted = max(accepted_entries, key=lambda item: item[0])
        else:
            accepted_index, accepted = None, None
        warnings = [
            f"duplicate session id {entry.session_id}"
            for _index, entry in entries
            if entry.session_id in duplicate_ids
        ]
        if warnings:
            status = "ambiguous"
        elif accepted is None:
            status = "pending output"
        elif latest_index > accepted_index:
            status = "pending output"
        elif accepted.panel_number < accepted.panels_planned:
            status = "active"
        else:
            status = "layer complete"

        if status == "pending output":
            next_mode = latest.mode
            next_layer = latest.layer
            next_panel_number = latest.panel_number
        elif status == "active" and accepted is not None:
            next_mode = next_continue_mode(accepted)
            next_layer = accepted.layer
            next_panel_number = accepted.panel_number + 1
        elif accepted is not None:
            next_mode = "new panel"
            next_layer = next_layer_after(accepted.layer) or ""
            next_panel_number = 1
        else:
            next_mode = "new panel"
            next_layer = next_layer_after(latest.layer) or ""
            next_panel_number = 1

        sessions.append(
            ContinueSession(
                root_id=root_id,
                latest_entry=latest,
                latest_index=latest_index,
                accepted_entry=accepted,
                accepted_index=accepted_index,
                status=status,
                next_mode=next_mode,
                next_layer=next_layer,
                next_panel_number=next_panel_number,
                warnings=sorted(set(warnings)),
            )
        )

    return sorted(sessions, key=lambda session: session.latest_index, reverse=True)


def describe_continue_session(session: ContinueSession) -> str:
    """Build one readable continue-menu line for a session."""
    latest = session.latest_entry
    prompt_position = f"{latest.panel_number} of {latest.panels_planned}"
    if session.accepted_entry is not None:
        accepted = session.accepted_entry
        accepted_text = (
            f"latest accepted panel {accepted.panel_number} of "
            f"{accepted.panels_planned}"
        )
    else:
        accepted_text = "no accepted image found"

    if session.status == "pending output":
        next_text = (
            f"pending prompt panel {prompt_position}; image not found | "
            f"next panel {session.next_panel_number} of {latest.panels_planned}"
        )
    elif session.status == "active":
        next_text = (
            f"next {session.next_mode}, panel {session.next_panel_number} "
            f"of {latest.panels_planned}"
        )
    elif session.next_layer:
        next_text = f"next layer {session.next_layer}, new panel"
    else:
        next_text = "choose a layer"
    warning = f" | {'; '.join(session.warnings)}" if session.warnings else ""
    return (
        f"{session.root_id} | {latest.layer} | latest prompt panel {prompt_position} | "
        f"{accepted_text} | {latest.mode} | {session.status} | {next_text}{warning}"
    )


def choose_continue_session(
    settings: OrderedDict[str, str], history: list[HistoryEntry]
) -> ContinueSession | None:
    """Let the user select one resumable session from newest-first state."""
    sessions = find_continue_sessions(settings, history)
    if not sessions:
        print("No continue sessions are available. Start with a new panel first.")
        return None

    print("continue sessions (newest first):")
    for index, session in enumerate(sessions, start=1):
        selectable = "not selectable" if session.status == "ambiguous" else "selectable"
        print(f"  {index}. {describe_continue_session(session)} | {selectable}")

    recommended = next(
        (index for index, session in enumerate(sessions, start=1) if session.status in {"pending output", "active"}),
        next((index for index, session in enumerate(sessions, start=1) if session.status != "ambiguous"), None),
    )
    if recommended is None:
        print("All continue sessions are ambiguous; start a new panel instead.")
        return None

    while True:
        print(
            f"  controls: Enter=recommended {recommended} | q=quit | "
            f"type number 1-{len(sessions)}"
        )
        answer = input("> ").strip()
        if answer == "":
            return sessions[recommended - 1]
        if is_quit_command(answer):
            raise UserQuit()
        if is_back_command(answer):
            return None
        if is_int(answer):
            index = int(answer)
            if 1 <= index <= len(sessions):
                session = sessions[index - 1]
                if session.status == "ambiguous":
                    print("That session has duplicate IDs and cannot be continued safely.")
                    continue
                return session
        print(f"Enter a number from 1 to {len(sessions)}, or press Enter for the recommendation.")


def pick_previous_run(
    history: list[HistoryEntry], allowed_modes: tuple[str, ...] | None = None
) -> HistoryEntry | None:
    """Let the user pick a previous run to reuse as this run's defaults.

    Runs are listed newest first and deduplicated by content combo (layer,
    world, mood, must, nice), keeping the newest of each combo, capped at 9
    so a single keypress selects any entry.
    """
    candidates: list[HistoryEntry] = []
    seen: set[tuple[str, str, str, str, str]] = set()
    for entry in reversed(history):
        if allowed_modes is not None and entry.mode not in allowed_modes:
            continue
        combo = (entry.layer, entry.world, entry.mood, entry.must_contain, entry.nice_to_have)
        if combo in seen:
            continue
        seen.add(combo)
        candidates.append(entry)
        if len(candidates) == 9:
            break
    if not candidates:
        print("No previous runs are available in the log.")
        return None

    print("previous runs (newest first):")
    for index, entry in enumerate(candidates, start=1):
        print(
            f"  {index}. [{entry.timestamp}] {entry.layer} | "
            f"{truncate(entry.world, 40)} | {truncate(entry.mood, 25)} | "
            f"must: {truncate(entry.must_contain, 45)}"
        )
    while True:
        print(f"  controls: Enter=back | q=quit | type number 1-{len(candidates)}")
        answer = input("> ").strip()
        if answer == "":
            return None
        if is_quit_command(answer):
            raise UserQuit()
        if is_back_command(answer):
            return None
        if is_int(answer):
            index = int(answer)
            if 1 <= index <= len(candidates):
                return candidates[index - 1]
        print(f"Enter a number from 1 to {len(candidates)}, or press Enter to go back.")

__all__ = tuple(name for name in globals() if not name.startswith("__"))
