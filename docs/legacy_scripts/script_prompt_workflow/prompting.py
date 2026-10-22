"""Bounded script prompt functions."""

from __future__ import annotations

from .log import (
    clean_for_log,
    is_enabled,
    make_root_hash,
    read_line,
    write_log,
)
from script_prompt_base import (
    BACK,
    CONFIRM_TOKENS,
    DEFAULT_CONSUMERS_EXTENSION,
    DEFAULT_CONSUMERS_ONLINE,
    DEFAULT_ONLINE_NAME,
    EXTENSION_NAMES,
    FOLDER_EXPLANATIONS,
    MODES,
    MULTILINE_SENTINEL,
    OrderedDict,
    PASTE_CAP,
    PATH_SETTINGS,
    Path,
    TOOL_ROOT,
    SETTING_KEYS,
    datetime,
)
from script_prompt_support import (
    SessionEntry,
    RunEntry,
)
def ask_yes_no(prompt: str, default: str = "n") -> bool:
    """Ask a yes/no question and return True for yes or False for no."""
    default = default.lower()
    while True:
        answer = read_line(f"{prompt} [{default}]: ").strip().lower()
        value = default if answer == "" else answer
        if value in {"y", "yes"}:
            return True
        if value in {"n", "no"}:
            return False
        print("Enter y or n (or q to quit).")


def prompt_text(prompt: str, default: str) -> str:
    """Ask a plain text question and return the answer or the shown default."""
    answer = read_line(f"{prompt} [{default}]: ").strip()
    return default if answer == "" else clean_for_log(answer)


def read_multiline_answer(sentinel: str = MULTILINE_SENTINEL) -> str:
    """Read a multi-line answer until a line equal to the sentinel, or EOF.

    Reads literal text via raw input(), so q/b are not special inside it; caps
    total size so a runaway paste cannot hang or exhaust memory.
    """
    print(f"  Paste or type your answer; finish with a line containing only {sentinel}:")
    collected: list[str] = []
    size = 0
    while True:
        try:
            line = input()
        except EOFError:
            break
        if line.strip().upper() == sentinel:
            break
        line_size = len(line) + 1
        if size + line_size > PASTE_CAP:
            remaining = max(0, PASTE_CAP - size - 1)
            if remaining:
                collected.append(line[:remaining])
            print("  Too long; using what was captured so far.")
            break
        size += line_size
        collected.append(line)
    return "\n".join(collected)


def confirm_or_enter(label: str, explanation: str, default: str, allow_back: bool = False) -> str | object:
    """Ask a free-text question in one step: keep the default or replace it.

    Enter keeps the shown default; typing anything makes that text the new
    value (always saved); `m` opens a multi-line capture; `b` (when allow_back)
    returns the BACK sentinel; `q` quits. Returns the value, or BACK.
    """
    print(f"\n{label}")
    for line in explanation.splitlines():
        print(f"  {line}")
    print(f"  current default: {default}")
    help_text = "Enter=keep | type a value | m=multi-line"
    if allow_back:
        help_text += " | b=back"
    help_text += " | q=quit"
    answer = read_line(f"  {help_text}: ").strip()
    low = answer.lower()
    if allow_back and low in {"b", "back"}:
        return BACK
    if low in {"m", "ml"}:
        text = read_multiline_answer()
        return clean_for_log(text) if text.strip() else default
    return clean_for_log(answer) if answer else default


def validate_path(value: str) -> tuple[bool, str]:
    """Validate a folder-path setting; return (ok, feedback message).

    Rejects empty input, control characters, and ``<>"|?*`` while permitting ``:`` for Windows
    drive letters; resolves relative paths against the repo root and reports whether the folder exists.
    """
    raw = value.strip()
    if not raw:
        return False, "  Please type a folder path."
    if any(ch in raw for ch in '<>"|?*') or any(ord(ch) < 32 for ch in raw):
        return False, "  That folder path has invalid characters; please type a valid path."
    try:
        path = Path(raw)
        resolved = (path if path.is_absolute() else TOOL_ROOT / path).resolve()
    except (OSError, ValueError, RuntimeError) as exc:
        return False, f"  That is not a usable path ({exc}); please type a valid folder path."
    if resolved.exists() and not resolved.is_dir():
        return False, f"  {resolved} is a file, not a folder; choose another path."
    state = "exists" if resolved.exists() else "will be created when needed"
    return True, f"  Saved folder: {resolved} ({state})."


def prompt_path(label: str, explanation: str, default: str) -> str:
    """Ask for a folder-path setting, validating it before moving on.

    Rejects a bare y/n (a confirm habit), validates the path, and reports the
    resolved folder and whether it exists, re-asking until the value is a usable
    path. Enter keeps the default; q quits.
    """
    print(f"\n{label}")
    for line in explanation.splitlines():
        print(f"  {line}")
    print(f"  current default: {default}")
    while True:
        answer = read_line("  Enter=keep | type a folder path | q=quit: ").strip()
        if answer.lower() in CONFIRM_TOKENS:
            print(
                "  That looks like a yes/no. Type the actual folder path, "
                "or press Enter to keep the default."
            )
            continue
        value = default if answer == "" else answer.strip()
        ok, feedback = validate_path(value)
        print(feedback)
        if ok:
            return value


def prompt_menu(
    label: str,
    explanation: str,
    options: tuple[tuple[str, tuple[str, ...], str], ...],
    default: str,
    allow_back: bool = False,
) -> str | object:
    """Ask a choice question selectable by number, letter, or full value.

    Returns the chosen value, or BACK when allow_back and the user types b.
    """
    print(f"\n{label}")
    if explanation:
        print(f"  {explanation}")
    for index, (value, keys, desc) in enumerate(options, start=1):
        keylabel = " / ".join((str(index),) + keys)
        print(f"  {keylabel} - {value}: {desc}")
    suffix = " | b=back" if allow_back else ""
    while True:
        answer = read_line(f"  {label} [{default}] (q=quit{suffix}): ").strip().lower()
        if allow_back and answer in {"b", "back"}:
            return BACK
        if answer == "":
            return default
        for index, (value, keys, _desc) in enumerate(options, start=1):
            if answer == str(index) or answer in keys or answer == value.lower():
                return value
        print("  Choose one of the listed options.")


def prompt_toggle(label: str, explanation: str, default: str) -> str:
    """Ask an on/off setting, accepting on/off or y/n; return 'on' or 'off'."""
    print(f"\n{label}")
    if explanation:
        print(f"  {explanation}")
    shown = "on" if default == "on" else "off"
    while True:
        answer = read_line(f"  {label} [{shown}] (on/off or y/n, q=quit): ").strip().lower()
        if answer == "":
            return shown
        if answer in {"on", "y", "yes", "1", "true"}:
            return "on"
        if answer in {"off", "n", "no", "0", "false"}:
            return "off"
        print("  Enter on/off or y/n.")


def prompt_copy_setting(default: str) -> str:
    """Ask whether to copy prompts to the clipboard; return 'yes' or 'no'."""
    toggled = prompt_toggle(
        "copy_to_clipboard",
        "Copy each generated prompt to the clipboard automatically.",
        "on" if is_enabled(default) else "off",
    )
    return "yes" if toggled == "on" else "no"


def prompt_backup_mode(default: str) -> str:
    """Ask the backup mode, accepting ask/always/never or y(=always)/n(=never)."""
    print("\nbackup_mode")
    print("  Backups save a Markdown copy of each generated prompt so you can reread it later.")
    while True:
        answer = read_line(
            f"  backup_mode [{default}] (ask / always / never, or y=always / n=never, q=quit): "
        ).strip().lower()
        if answer == "":
            return default
        if answer in {"always", "y", "yes"}:
            return "always"
        if answer in {"never", "n", "no"}:
            return "never"
        if answer == "ask":
            return "ask"
        print("  Enter ask/always/never or y/n.")


def walk_settings(settings: OrderedDict[str, str]) -> tuple[OrderedDict[str, str], bool]:
    """Let the user review and change persistent settings (mode is skipped)."""
    updated = OrderedDict(settings)
    print("Settings: answer each question; type q at any prompt to quit.")
    for key in SETTING_KEYS:
        if key == "mode":
            continue
        if key == "assist_mode":
            updated[key] = prompt_toggle(
                "assist_mode",
                "Optional copy-paste LLM help during the interview (default on).",
                updated[key],
            )
        elif key == "copy_to_clipboard":
            updated[key] = prompt_copy_setting(updated[key])
        elif key == "backup_mode":
            updated[key] = prompt_backup_mode(updated[key])
        elif key in PATH_SETTINGS:
            updated[key] = prompt_path(key, FOLDER_EXPLANATIONS.get(key, ""), updated[key])
        else:
            raise RuntimeError(f"unsupported setting key: {key}")
    return updated, updated != settings


def resolve_mode(answer: str) -> str | None:
    """Translate a mode answer (digit, short key, or full name) into a mode."""
    table = {"1": "new script prompt", "n": "new script prompt", "2": "meta prompt", "m": "meta prompt"}
    if answer in MODES:
        return answer
    return table.get(answer)


def print_mode_menu() -> None:
    """Show the mode menu with explanations and command keys."""
    print("\nWhat should this run generate?")
    print(
        "  1 / n - new script prompt: a prompt that instructs an LLM to BUILD a new "
        "prompt-builder script for you."
    )
    print(
        "  2 / m - meta prompt: a reusable prompt that teaches an LLM HOW to build "
        "prompt-builder scripts in general (no specific script)."
    )
    print("  commands: r = reprint last prompt | s = settings | q = quit")


def ask_mode(
    settings: OrderedDict[str, str],
    history: list[RunEntry],
    sessions: list[SessionEntry],
    drafts: "dict[str, RunEntry]",
    devlog: list[str],
    reprint_source: RunEntry | None,
) -> str:
    """Ask for the run mode or handle the r/s commands (q quits via read_line).

    The r/last reprint reproduces the active session's most recent completed
    prompt.
    """
    print_mode_menu()
    while True:
        answer = read_line(f"  mode [{settings['mode']}]: ").strip().lower()
        value = settings["mode"] if answer == "" else answer
        if value in {"s", "settings"}:
            new_settings, _changed = walk_settings(settings)
            settings.clear()
            settings.update(new_settings)
            write_log(settings, history, sessions, drafts, devlog)
            print_mode_menu()
            continue
        if value in {"r", "last"}:
            if reprint_source is None:
                print("No previous run in this session to reprint.")
                continue
            from .output import build_output_safely, emit_output

            output = build_output_safely(settings, reprint_source)
            if output is None:
                raise SystemExit(1)
            emit_output(settings, output)
            raise SystemExit(0)
        resolved = resolve_mode(value)
        if resolved is not None:
            settings["mode"] = resolved
            return resolved
        print("  Choose 1/n or 2/m, or r / s / q.")


def pick_session(sessions: list[SessionEntry]) -> SessionEntry:
    """List saved sessions newest-first and let the user pick one by number."""
    ordered = list(reversed(sessions))
    print("\nSaved sessions (newest first):")
    for number, session in enumerate(ordered, start=1):
        print(f"  {number}. {session.name} [{session.root}] (created {session.created})")
    while True:
        answer = read_line(f"  pick a session 1-{len(ordered)} [1] (q=quit): ").strip().lower()
        if answer == "":
            return ordered[0]
        if answer.isdigit():
            index = int(answer)
            if 1 <= index <= len(ordered):
                return ordered[index - 1]
        print("  Enter a listed number.")


def choose_session(
    settings: OrderedDict[str, str],
    history: list[RunEntry],
    sessions: list[SessionEntry],
    drafts: "dict[str, RunEntry]",
    devlog: list[str],
) -> SessionEntry:
    """Choose the active session: Continue a saved one, or start a named New one.

    A New session generates a root hash and is written to the log immediately,
    so it persists even if the user quits before completing a run.
    """
    if sessions:
        choice = prompt_menu(
            "Start",
            "Continue a saved session or start a new one.",
            (
                ("continue", ("c",), "resume a saved session and its answers"),
                ("new", ("n",), "start a fresh session"),
            ),
            "continue",
        )
        if choice == "continue":
            return pick_session(sessions)
    name = confirm_or_enter(
        "Name this session",
        "A short label so you can find it later in Continue.",
        "untitled session",
    )
    session = SessionEntry(
        created=datetime.now().strftime("%Y-%m-%d %H:%M"), root=make_root_hash(), name=name
    )
    sessions.append(session)
    write_log(settings, history, sessions, drafts, devlog)
    print(f"Started session '{session.name}' [{session.root}].")
    return session


def ask_llm_target(default: str, allow_back: bool = False) -> str | object:
    """Ask where the generated prompt will run: extension or online LLM."""
    return prompt_menu(
        "Where will you run the generated prompt?",
        "This changes whether the prompt may reference your repo files.",
        (
            (
                "extension",
                ("e",),
                "a VS Code AI extension (Claude or Codex) that can read repo files",
            ),
            (
                "online",
                ("o",),
                "an online LLM (ChatGPT, Claude web, ...) that cannot see your files",
            ),
        ),
        default,
        allow_back=allow_back,
    )


def ask_llm_name(
    llm_target: str, current_name: str, session_last: RunEntry | None, allow_back: bool = False
) -> str | object:
    """Ask which extension (Claude/Codex) or the online LLM's name."""
    if llm_target == "extension":
        default = current_name if current_name in EXTENSION_NAMES else (
            session_last.llm_name if session_last and session_last.llm_name in EXTENSION_NAMES else "Claude"
        )
        return prompt_menu(
            "Which VS Code AI extension?",
            "Only Claude and Codex-like extensions are supported; this selects the memory file the prompt follows.",
            (
                ("Claude", ("c",), "follows CLAUDE.md by absolute path"),
                ("Codex", ("x",), "follows AGENTS.md and the .agents folder"),
            ),
            default,
            allow_back=allow_back,
        )
    default = current_name or (session_last.llm_name if session_last and session_last.llm_name else DEFAULT_ONLINE_NAME)
    return confirm_or_enter(
        "Name of the online LLM", "Only used to address the prompt.", default, allow_back=allow_back
    )


def default_for_field(attr: str, llm_target: str, default: str) -> str:
    """Pick a field default, choosing the target-specific consumers default."""
    if attr == "consumers_next_action":
        return DEFAULT_CONSUMERS_ONLINE if llm_target == "online" else DEFAULT_CONSUMERS_EXTENSION
    return default


def risk_menu(default: str, allow_back: bool = False) -> str | object:
    """Ask the cost-of-error level via a friendly menu."""
    return prompt_menu(
        "How costly is a mistake here?",
        "Controls how much the receiving LLM checks with you before acting.",
        (
            ("low", ("l",), "proceed with checkpoints"),
            ("medium", ("m",), "confirm key decisions first"),
            ("high", ("h",), "confirm every decision and propose guardrails"),
        ),
        default,
        allow_back=allow_back,
    )


def print_interview_warning() -> None:
    """Warn about multi-line pastes and remind the user of m/b/q."""
    print(
        "\nAnswering tips: type m for a multi-line answer (paste, then a line with only END). "
        "Type b to go back to the previous question, q to quit."
    )
    print(
        "Note: pasting several lines directly will spill into the next questions - use m for that."
    )

__all__ = tuple(name for name in globals() if not name.startswith("__"))
