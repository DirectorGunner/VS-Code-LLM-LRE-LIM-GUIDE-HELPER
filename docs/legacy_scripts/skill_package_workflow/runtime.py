"""Bounded skill package prompt functions."""

from __future__ import annotations

from .basics import (
    format_devlog_lines,
    is_enabled,
    read_log,
    write_log,
)
from .cli import (
    build_arg_parser,
)
from .cli_sources import (
    clipboard_payload,
    copy_to_clipboard,
    save_prompt_backup,
)
from .output import (
    build_output_safely,
)
from .prompts import (
    ask_yes_no,
    walk_settings,
)
from .run import (
    ask_run,
    build_workflow_paths,
)
from .sources import (
    choose_session,
)
from skill_package_prompt_base import (
    CliError,
    LOG_PATH,
    OPTIONAL_DEPENDENCIES,
    OPTIONAL_MODULES,
    QuitRequested,
    ctypes,
    importlib,
    os,
    subprocess,
    sys,
    wintypes,
    OrderedDict,
)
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
    """Treat at most two console processes as one-click ownership; fail safe to pause on probe errors."""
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


def emit_output(settings: OrderedDict[str, str], output: str) -> None:
    """Copy the prompt to the clipboard when enabled, then print the output."""
    payload = clipboard_payload(output)
    if is_enabled(settings["copy_to_clipboard"]):
        copied, message = copy_to_clipboard(payload)
        if copied:
            print("Copied generated prompt to clipboard.")
        else:
            print(f"Clipboard copy skipped: {message}.")
    print(output)


def run_interactive() -> int:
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
        # last completed run.
        defaults_source = drafts.get(active.root) or last_completed
        run = ask_run(
            settings, history, sessions, drafts, devlog, events, active, defaults_source, last_completed
        )

        # Build (and verify) before logging so a failed build never records a
        # history line that would poison later r/last runs.
        output = build_output_safely(settings, run, len(history) + 1)
        if output is None:
            return 1

        history.append(run)
        drafts[active.root] = run  # the draft now reflects the completed run
        assist_on = is_enabled(settings["assist_mode"])
        prompt_archive_path, _ = build_workflow_paths(settings, run)
        events.append(f"emitted skill build-prompt; archive target {prompt_archive_path}")
        devlog.extend(format_devlog_lines(len(history), run, assist_on, events))
        write_log(settings, history, sessions, drafts, devlog)
        emit_output(settings, output)
        save_prompt_backup(settings, clipboard_payload(output), run)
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


def main(argv: list[str] | None = None) -> int:
    """Run the script; no argv preserves the original interactive behavior."""
    args = [] if argv is None else list(argv)
    if not args:
        return run_interactive()
    parser = build_arg_parser()
    namespace = parser.parse_args(args)
    handler = getattr(namespace, "handler", None)
    if handler is None:
        return run_interactive()
    try:
        return handler(namespace)
    except CliError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

__all__ = tuple(name for name in globals() if not name.startswith("__"))
