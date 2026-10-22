"""Bounded script prompt functions."""

from __future__ import annotations

from .log import (
    format_devlog_lines,
    is_enabled,
    read_log,
    write_log,
)
from .prompting import (
    ask_yes_no,
    choose_session,
    walk_settings,
)
from .run import (
    ask_run,
    build_output_safely,
    build_workflow_paths,
)
from script_prompt_base import (
    CLOSING_MARKER,
    LOG_PATH,
    OPENING_MARKER,
    OPTIONAL_DEPENDENCIES,
    OPTIONAL_MODULES,
    Path,
    QuitRequested,
    ctypes,
    datetime,
    importlib,
    os,
    subprocess,
    sys,
    wintypes,
    OrderedDict,
)
def copy_to_clipboard(text: str) -> tuple[bool, str]:
    """Copy text on Windows; SetClipboardData success transfers HGLOBAL ownership to the clipboard."""
    if os.name != "nt":
        return False, "clipboard copy is only implemented for Windows"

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
    """Return only the text between the terminal markers."""
    start = output.find(OPENING_MARKER)
    end = output.find(CLOSING_MARKER)
    if start == -1 or end == -1 or end <= start:
        return output
    return output[start + len(OPENING_MARKER):end].strip("\n")


def backup_filename(mode: str, timestamp: datetime | None = None) -> str:
    """Build the timestamped Markdown backup file name from the run mode."""
    stamp = (timestamp or datetime.now()).strftime("%Y%m%d-%H%M%S")
    slug = mode.replace(",", "").replace(" ", "-")
    return f"{stamp}-{slug}.md"


def save_prompt_backup(
    settings: OrderedDict[str, str], prompt_text_value: str, mode: str
) -> Path | None:
    """Optionally save the prompt backup based on the backup_mode setting."""
    backup_mode = settings["backup_mode"]
    if backup_mode == "never":
        return None
    folder = Path(settings["backup_folder"])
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
        path = folder / backup_filename(mode)
        path.write_text(prompt_text_value + "\n", encoding="utf-8", newline="\n")
    except (EOFError, QuitRequested):
        print("\nBackup skipped.")
        return None
    except OSError as exc:
        print(f"Backup not saved: {exc}")
        return None
    print(f"Saved prompt backup: {path}")
    return path


def pip_install(package: str) -> bool:
    """Install one package into the active interpreter with pip."""
    try:
        result = subprocess.run(
            [sys.executable, "-m", "pip", "install", package],
            capture_output=True,
            text=True,
            timeout=600,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"Could not run pip: {exc}")
        return False
    if result.returncode != 0:
        tail = (result.stderr or result.stdout).strip().splitlines()[-3:]
        print("pip install failed:")
        for line in tail:
            print(f"  {line}")
    return result.returncode == 0


def offer_optional_dependencies(settings: OrderedDict[str, str]) -> None:
    """Offer to install missing optional packages the assist loop would use.

    Only acts when the assist loop is on and a package is missing. On a
    non-interactive run it prints a one-line hint instead of prompting.
    """
    if not is_enabled(settings["assist_mode"]):
        return
    for import_name, pip_name, reason in OPTIONAL_DEPENDENCIES:
        if OPTIONAL_MODULES.get(import_name) is not None:
            continue
        if not (sys.stdin.isatty() and sys.stdout.isatty()):
            print(f"Tip: 'pip install {pip_name}' for {reason}.")
            continue
        if not ask_yes_no(
            f"Optional package '{pip_name}' ({reason}) is not installed. Install it now?", "n"
        ):
            print(f"Continuing without {pip_name}; standard-library parsing will be used.")
            continue
        print(f"Installing {pip_name} ...")
        if pip_install(pip_name):
            try:
                OPTIONAL_MODULES[import_name] = importlib.import_module(import_name)
                print(f"Installed {pip_name}.")
            except ImportError:
                print(f"Installed {pip_name}, but importing it still failed; using stdlib parsing.")
        else:
            print(f"Could not install {pip_name}; using standard-library parsing.")


def console_will_close_on_exit() -> bool:
    """Treat probe errors or at most two console processes (Python plus launcher) as one-click exit."""
    if os.name != "nt":
        return False
    try:
        process_list = (wintypes.DWORD * 8)()
        count = ctypes.windll.kernel32.GetConsoleProcessList(process_list, 8)
    except (AttributeError, OSError):
        return True
    if count == 0:
        return True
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


def emit_output(settings: OrderedDict[str, str], output: str) -> str:
    """Copy and print the prompt, returning the exact reusable payload."""
    payload = clipboard_payload(output)
    if is_enabled(settings["copy_to_clipboard"]):
        copied, message = copy_to_clipboard(payload)
        if copied:
            print("Copied generated prompt to clipboard.")
        else:
            print(f"Clipboard copy skipped: {message}.")
    print(output)
    return payload


def main() -> int:
    """Run the interactive script and return a process exit code."""
    settings, history, sessions, drafts, devlog, issues, first_run = read_log()
    events: list[str] = []
    if issues:
        print("Log had unparseable or missing values; built-in defaults were used where needed.")
    try:
        if first_run:
            print(f"No {LOG_PATH.name} found; first run setup will create it.")
            write_log(settings, history, sessions, drafts, devlog)
            settings, _changed = walk_settings(settings)
            write_log(settings, history, sessions, drafts, devlog)

        offer_optional_dependencies(settings)
        active = choose_session(settings, history, sessions, drafts, devlog)
        last_completed = next((e for e in reversed(history) if e.session == active.root), None)
        # Resume the session's latest answers: prefer the saved draft, else the
        # last completed run; reprint always uses a completed run.
        defaults_source = drafts.get(active.root) or last_completed
        run = ask_run(
            settings, history, sessions, drafts, devlog, events, active, defaults_source, last_completed
        )

        # Build (and verify) before logging so a failed build never records a
        # history line that would poison later `last` runs.
        output = build_output_safely(settings, run)
        if output is None:
            return 1

        history.append(run)
        drafts[active.root] = run  # the draft now reflects the completed run
        assist_on = is_enabled(settings["assist_mode"]) and run.mode == "new script prompt"
        if run.llm_target == "online":
            target_tag = "online"
            events.append("emitted (online; not archived to repo)")
        else:
            target_tag = f"extension:{run.llm_name}"
            prompt_archive_path, _ = build_workflow_paths(settings, run)
            events.append(f"emitted build-prompt archived at {prompt_archive_path}")
        devlog.extend(format_devlog_lines(len(history), run, assist_on, target_tag, events))
        write_log(settings, history, sessions, drafts, devlog)
        payload = emit_output(settings, output)
        save_prompt_backup(settings, payload, run.mode)
        return 0
    except QuitRequested:
        print("\nQuit; the log remains valid.")
        return 0
    except KeyboardInterrupt:
        print("\nInterrupted; log remains valid.")
        return 130
    except EOFError:
        print("\nInput ended unexpectedly; no run was recorded and the log remains valid.")
        return 1
    finally:
        pause_before_exit_if_needed()

__all__ = tuple(name for name in globals() if not name.startswith("__"))
