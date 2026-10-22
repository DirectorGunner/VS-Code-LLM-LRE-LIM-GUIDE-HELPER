"""Bounded parallax prompt functions."""

from __future__ import annotations

from .artifacts import (
    absolute_artifact_folder,
    ensure_artifact_folder_if_requested,
    prompt_artifact_filename,
    save_text_without_overwrite,
    script_prompt_archive_paths,
)
from .history import (
    generate_session_id,
)
from .interview import (
    ask_run,
)
from .log import (
    UserQuit,
    is_enabled,
    read_log,
    write_log,
)
from .prompt import (
    build_output_safely,
)
from .prompting import (
    ask_yes_no,
)
from .workspace import (
    ensure_output_folder_if_requested,
    run_pillow_preflight,
    walk_settings,
)
from parallax_prompt_support import (
    CLOSING_MARKER,
    LAYER_RECIPES,
    LOG_PATH,
    OPENING_MARKER,
    Path,
    cache,
    ctypes,
    os,
    sys,
    wintypes,
    HistoryEntry,
    OrderedDict,
)
def verify_no_brackets(text: str) -> None:
    """Raise an error if generated text still has square-bracket placeholders."""
    if "[" in text or "]" in text:
        raise RuntimeError("generated text still contains bracket placeholders")


REQUIRED_PROMPT_SECTIONS = (
    "\nBRIEF\n",
    "\nCOMPOSITION\n",
    "\nEXCLUDE (hard):",
    "Before rendering, confirm to yourself:",
)


def verify_prompt(prompt: str) -> None:
    """Check that a generated prompt has the required sections and one recipe.

    The function raises RuntimeError when a prompt is incomplete or ambiguous.
    """
    verify_no_brackets(prompt)
    for section in REQUIRED_PROMPT_SECTIONS:
        if section not in prompt:
            raise RuntimeError(
                f"generated prompt is missing the {section.strip()} section"
            )
    recipe_count = sum(prompt.count(recipe) for recipe in LAYER_RECIPES.values())
    if recipe_count != 1:
        raise RuntimeError(
            f"generated prompt contains {recipe_count} Layer Recipes; expected exactly 1"
        )


@cache
def _clipboard_apis() -> tuple[object, object]:
    """Configure and cache the Windows clipboard API handles."""
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32

    user32.OpenClipboard.argtypes = [wintypes.HWND]
    user32.OpenClipboard.restype = wintypes.BOOL
    user32.EmptyClipboard.argtypes = []
    user32.EmptyClipboard.restype = wintypes.BOOL
    user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
    user32.SetClipboardData.restype = wintypes.HANDLE
    user32.CloseClipboard.argtypes = []
    user32.CloseClipboard.restype = wintypes.BOOL

    kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = wintypes.HANDLE
    kernel32.GlobalLock.argtypes = [wintypes.HANDLE]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [wintypes.HANDLE]
    kernel32.GlobalUnlock.restype = wintypes.BOOL
    kernel32.GlobalFree.argtypes = [wintypes.HANDLE]
    kernel32.GlobalFree.restype = wintypes.HANDLE
    return user32, kernel32


def copy_to_clipboard(text: str) -> tuple[bool, str]:
    """Copy text to the Windows clipboard using only the standard library.

    Returns a success flag and error text. SetClipboardData success transfers HGLOBAL ownership to
    Windows; every earlier failure frees the handle locally.
    """
    if os.name != "nt":
        return False, "clipboard copy is only implemented for Windows"

    user32, kernel32 = _clipboard_apis()

    cf_unicode_text = 13
    gmem_moveable = 0x0002
    data = (text + "\0").encode("utf-16-le")

    handle = kernel32.GlobalAlloc(gmem_moveable, len(data))
    if not handle:
        return False, "GlobalAlloc failed"

    locked = kernel32.GlobalLock(handle)
    if not locked:
        kernel32.GlobalFree(handle)
        return False, "GlobalLock failed"

    ctypes.memmove(locked, data, len(data))
    kernel32.GlobalUnlock(handle)

    if not user32.OpenClipboard(None):
        kernel32.GlobalFree(handle)
        return False, "OpenClipboard failed"

    try:
        user32.EmptyClipboard()
        if not user32.SetClipboardData(cf_unicode_text, handle):
            kernel32.GlobalFree(handle)
            return False, "SetClipboardData failed"
    finally:
        user32.CloseClipboard()

    return True, ""


def clipboard_payload(output: str) -> str:
    """Extract just the paste-ready prompt section from the terminal output."""
    # Only the content between the markers is the paste-ready unit; the
    # markers, footer, and follow-up section are terminal-only guidance.
    start = output.find(OPENING_MARKER)
    end = output.find(CLOSING_MARKER)
    if start == -1 or end == -1 or end <= start:
        return output
    return output[start + len(OPENING_MARKER):end].strip("\n")


def save_prompt_backup(
    settings: OrderedDict[str, str], prompt_text_value: str, run: HistoryEntry
) -> Path | None:
    """Optionally save the prompt backup based on the backup_mode setting.

    If piped input runs out at the ask question, the backup is skipped
    silently instead of crashing after the prompt was already emitted.
    """
    backup_mode = settings["backup_mode"]
    if backup_mode == "never":
        return None
    folder = absolute_artifact_folder(settings["backup_folder"])
    should_save = backup_mode == "always"
    try:
        if backup_mode == "ask":
            should_save = ask_yes_no(f"Save a Markdown backup to {folder}?", "n")
        if not should_save:
            return None
        if not folder.exists():
            if not ask_yes_no(f"Backup folder does not exist: {folder}. Create it?", "n"):
                print("Backup not saved; folder was not created.")
                return None
            folder.mkdir(parents=True, exist_ok=True)
    except EOFError:
        print("\nInput ended; backup skipped.")
        return None
    except UserQuit:
        print("\nBackup skipped.")
        return None
    path = folder / prompt_artifact_filename(run, "backup")
    try:
        return save_text_without_overwrite(path, prompt_text_value + "\n", "prompt backup")
    except (OSError, RuntimeError) as exc:
        print(f"Prompt backup was not saved: {exc}")
        return None


def save_script_prompt_archive(
    settings: OrderedDict[str, str], run: HistoryEntry, prompt_text_value: str
) -> Path | None:
    """Save the paste-ready prompt to the script-owned prompt archive file.

    The sibling log stores variables only, so this separate Markdown file is a
    clean user-facing backup of exactly what the script copied to the clipboard.
    A failed archive write is reported but does not stop prompt printing.
    """
    if not ensure_artifact_folder_if_requested(
        settings["prompts_given_folder"], "Prompt archive"
    ):
        print("Warning: script prompt archive was not saved.")
        return None

    _relative_path, absolute_path = script_prompt_archive_paths(settings, run)
    path = Path(absolute_path)
    try:
        saved_path = save_text_without_overwrite(
            path, prompt_text_value + "\n", "script prompt archive"
        )
    except (OSError, RuntimeError) as exc:
        print(f"Warning: script prompt archive was not saved: {exc}")
        return None

    return saved_path


def console_will_close_on_exit() -> bool:
    """Detect a one-click launch whose console window dies with this process.

    On Windows, GetConsoleProcessList counts the processes attached to this
    console. One or two (python, or the py launcher plus python) means nothing
    else owns the window, so it closes the moment the script exits. From a
    shell, the shell itself stays attached and keeps the window alive.
    """
    if os.name != "nt":
        return False
    try:
        process_list = (wintypes.DWORD * 8)()
        get_processes = ctypes.windll.kernel32.GetConsoleProcessList
        get_processes.argtypes = [ctypes.POINTER(wintypes.DWORD), wintypes.DWORD]
        get_processes.restype = wintypes.DWORD
        count = get_processes(process_list, 8)
    except (AttributeError, OSError):
        return True  # fall back to the cautious isatty heuristic: pause
    if count == 0:
        return True  # API failed; pausing is the safe default
    return count <= 2


def should_pause_before_exit() -> bool:
    """Return True when an interactive one-click launch should pause at exit."""
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        return False
    term_program = os.environ.get("TERM_PROGRAM", "").lower()
    if "vscode" in term_program:
        return False
    if os.environ.get("VSCODE_INJECTION") or os.environ.get("VSCODE_PID"):
        return False
    return console_will_close_on_exit()


def pause_before_exit_if_needed() -> None:
    """Keep one-click terminal windows open long enough for manual copying."""
    if should_pause_before_exit():
        try:
            input("Press Enter to exit.")
        except (EOFError, KeyboardInterrupt):
            pass


def emit_output(settings: OrderedDict[str, str], output: str, payload: str | None = None) -> None:
    """Copy the prompt to the clipboard when enabled, then print all output."""
    if is_enabled(settings["copy_to_clipboard"]):
        copied, message = copy_to_clipboard(payload if payload is not None else clipboard_payload(output))
        if copied:
            print("Copied generated prompt to clipboard.")
        else:
            print(f"Clipboard copy skipped: {message}.")
    print(output)


def ensure_run_metadata(run: HistoryEntry, history: list[HistoryEntry]) -> None:
    """Attach session metadata to new runs that do not already have it."""
    if run.session_id:
        return
    session_id = generate_session_id(history)
    run.session_id = session_id
    run.root_id = session_id
    run.parent_id = "none"
    run.pass_type = "new"
    run.review = "manual"
    run.overrides = "manual"


def main() -> int:
    """Run the interactive prompt builder and return a process exit code.

    Return 0 for success or clean quit, 1 for build/EOF failure, and 130 for KeyboardInterrupt.
    """
    settings, history, issues, first_run = read_log()
    if issues:
        print(
            "Log had unparseable or missing values; built-in defaults were used where needed."
        )
    try:
        pillow_status = run_pillow_preflight()

        if first_run:
            print(f"No {LOG_PATH.name} found; first run setup will create it.")
            write_log(settings, history)
            settings, _changed = walk_settings(settings, history)
            write_log(settings, history)

        run = ask_run(settings, history, pillow_status)
        ensure_run_metadata(run, history)

        if run.reprint_only:
            output = build_output_safely(
                settings, run, history=history, pillow_status=pillow_status
            )
            if output is None:
                return 1
            emit_output(settings, output)
            return 0

        ensure_output_folder_if_requested(settings["output_folder"])

        # Build (and verify) before logging so a failed build never records a
        # history line that would poison later `last` runs.
        output = build_output_safely(
            settings, run, history=history, pillow_status=pillow_status
        )
        if output is None:
            return 1

        prompt_payload = clipboard_payload(output)
        history.append(run)
        write_log(settings, history)
        save_script_prompt_archive(settings, run, prompt_payload)
        emit_output(settings, output, prompt_payload)
        save_prompt_backup(settings, prompt_payload, run)
        return 0
    except KeyboardInterrupt:
        print("\nInterrupted; log remains valid.")
        return 130
    except EOFError:
        print("\nInput ended unexpectedly; no run was recorded and the log remains valid.")
        return 1
    except UserQuit:
        print("\nQuit; no run was recorded and the log remains valid.")
        return 0
    finally:
        pause_before_exit_if_needed()

__all__ = tuple(name for name in globals() if not name.startswith("__"))
