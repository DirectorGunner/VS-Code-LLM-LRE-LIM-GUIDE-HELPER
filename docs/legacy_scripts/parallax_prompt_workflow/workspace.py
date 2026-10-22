"""Bounded parallax prompt functions."""

from __future__ import annotations

from .log import (
    GoBack,
    handle_navigation_command,
    is_enabled,
)
from .prompting import (
    ask_yes_no,
    default_source_label,
    field_history,
    format_prompt_controls,
    prompt_block,
    prompt_int,
    prompt_text,
    prompt_text_with_history,
)
from parallax_prompt_support import (
    BACKUP_MODES,
    DEFAULT_SETTINGS,
    GREEN_MATTE,
    OrderedDict,
    Path,
    PillowStatus,
    TOOL_ROOT,
    SETTING_KEYS,
    json,
    re,
    subprocess,
    sys,
    HistoryEntry,
)
def find_workspace_file() -> Path | None:
    """Return a VS Code workspace file from this repo's `_workspace/` folder, if any.

    Repo-name-agnostic: picks the first `*.code-workspace` found, so the repo can be
    renamed freely. (`_workspace/` is local and gitignored.)
    """
    workspace_dir = TOOL_ROOT / "_workspace"
    if not workspace_dir.is_dir():
        return None
    workspaces = sorted(workspace_dir.glob("*.code-workspace"))
    return workspaces[0] if workspaces else None


def read_workspace_json(workspace_path: Path) -> tuple[dict[str, object] | None, str]:
    """Read a VS Code workspace JSON file without failing the whole script."""
    try:
        data = json.loads(workspace_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return None, f"could not read workspace file ({exc})"
    if not isinstance(data, dict):
        return None, "workspace file did not contain a JSON object"
    return data, ""


def workspace_folder_roots(
    workspace_data: dict[str, object], workspace_path: Path
) -> dict[str, Path]:
    """Map folder names last-wins and add ``default`` for the first valid workspace folder."""
    roots: dict[str, Path] = {}
    folders = workspace_data.get("folders", [])
    if not isinstance(folders, list):
        return roots
    for item in folders:
        if not isinstance(item, dict):
            continue
        raw_path = item.get("path")
        if not isinstance(raw_path, str) or not raw_path.strip():
            continue
        raw_name = item.get("name")
        folder_path = Path(raw_path)
        if not folder_path.is_absolute():
            folder_path = workspace_path.parent / folder_path
        resolved = folder_path.resolve()
        if isinstance(raw_name, str) and raw_name.strip():
            roots[raw_name] = resolved
        roots.setdefault("default", resolved)
    return roots


def expand_workspace_folder_vars(
    value: str, workspace_data: dict[str, object], workspace_path: Path
) -> str:
    """Expand simple VS Code ${workspaceFolder} variables in path settings."""
    roots = workspace_folder_roots(workspace_data, workspace_path)
    if not roots:
        roots["default"] = TOOL_ROOT

    def replace_match(match: re.Match[str]) -> str:
        """Resolve one workspaceFolder placeholder against named or default roots."""
        folder_name = match.group(1)
        if folder_name:
            return str(roots.get(folder_name, TOOL_ROOT))
        return str(roots.get("default", TOOL_ROOT))

    return re.sub(r"\$\{workspaceFolder(?::([^}]+))?\}", replace_match, value)


def resolve_workspace_path(
    value: str, workspace_data: dict[str, object], workspace_path: Path
) -> Path:
    """Expand workspace variables, but resolve any remaining relative path against ``TOOL_ROOT``."""
    expanded = expand_workspace_folder_vars(value.strip(), workspace_data, workspace_path)
    path = Path(expanded)
    if path.is_absolute():
        return path.resolve()
    return (TOOL_ROOT / path).resolve()


def discover_workspace_python() -> tuple[Path, str, Path | None, str]:
    """Find the Python interpreter declared by the VS Code workspace."""
    fallback = Path(sys.executable).resolve()
    workspace_path = find_workspace_file()
    if workspace_path is None:
        return fallback, "current Python fallback", None, "workspace file not found"

    workspace_data, issue = read_workspace_json(workspace_path)
    if workspace_data is None:
        return fallback, "current Python fallback", workspace_path, issue

    settings = workspace_data.get("settings", {})
    if not isinstance(settings, dict):
        return fallback, "current Python fallback", workspace_path, "workspace settings missing"
    raw_python = settings.get("python.defaultInterpreterPath")
    if not isinstance(raw_python, str) or not raw_python.strip():
        return (
            fallback,
            "current Python fallback",
            workspace_path,
            "python.defaultInterpreterPath missing",
        )

    python_path = resolve_workspace_path(raw_python, workspace_data, workspace_path)
    if not python_path.is_file():
        return (
            fallback,
            "current Python fallback",
            workspace_path,
            f"workspace interpreter not found: {python_path}",
        )
    return python_path, "workspace python.defaultInterpreterPath", workspace_path, ""


def check_pillow_status(
    python_path: Path,
    python_source: str,
    workspace_path: Path | None,
    message: str = "",
) -> PillowStatus:
    """Check whether Pillow is importable from the selected Python interpreter."""
    code = (
        "import importlib.util, sys\n"
        "spec = importlib.util.find_spec('PIL')\n"
        "if spec is None:\n"
        "    print('MISSING')\n"
        "    raise SystemExit(0)\n"
        "import PIL\n"
        "print('FOUND ' + getattr(PIL, '__version__', 'unknown'))\n"
    )
    try:
        result = subprocess.run(
            [str(python_path), "-B", "-c", code],
            capture_output=True,
            text=True,
            timeout=15,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return PillowStatus(
            python_path=python_path,
            python_source=python_source,
            workspace_path=workspace_path,
            available=False,
            message=f"{message}; Pillow check failed ({exc})".strip("; "),
        )

    output = result.stdout.strip()
    if result.returncode != 0:
        detail = result.stderr.strip() or output or f"exit code {result.returncode}"
        return PillowStatus(
            python_path=python_path,
            python_source=python_source,
            workspace_path=workspace_path,
            available=False,
            message=f"{message}; Pillow check failed ({detail})".strip("; "),
        )
    if output.startswith("FOUND "):
        return PillowStatus(
            python_path=python_path,
            python_source=python_source,
            workspace_path=workspace_path,
            available=True,
            version=output.removeprefix("FOUND ").strip() or "unknown",
            message=message,
        )
    return PillowStatus(
        python_path=python_path,
        python_source=python_source,
        workspace_path=workspace_path,
        available=False,
        message=message or "Pillow not installed",
    )


def install_pillow(python_path: Path) -> tuple[bool, str]:
    """Install Pillow into the selected interpreter with pip."""
    try:
        result = subprocess.run(
            [str(python_path), "-m", "pip", "install", "Pillow"],
            text=True,
            timeout=300,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, str(exc)
    if result.returncode != 0:
        return False, f"pip exited with code {result.returncode}"
    return True, ""


def pillow_workflow_line(status: PillowStatus | None) -> str:
    """Build workflow guidance for image metadata verification."""
    if status is None:
        return (
            "- Image verification environment: no Pillow preflight was run; use a "
            "non-mutating fallback metadata check and record that Pillow status was "
            "not checked in the work log."
        )
    if status.available:
        return (
            "- Image verification environment: Python checked "
            f"({status.python_source}) at {status.python_path}; Pillow "
            f"{status.version} is available, so you may use Pillow for image "
            "metadata checks and record that in the work log."
        )
    return (
        "- Image verification environment: Python checked "
        f"({status.python_source}) at {status.python_path}; Pillow unavailable. "
        "Use a non-mutating fallback metadata check and record `Pillow unavailable` "
        "in the work log."
    )


def print_pillow_status(status: PillowStatus) -> None:
    """Print a concise terminal preflight summary."""
    if status.available:
        print(
            f"Python ({status.python_source}): {status.python_path} | "
            f"Pillow: {status.version}"
        )
    else:
        suffix = f" ({status.message})" if status.message else ""
        print(
            f"Python ({status.python_source}): {status.python_path} | "
            f"Pillow: unavailable{suffix}"
        )


def run_pillow_preflight() -> PillowStatus:
    """Check Pillow and optionally install it when the user approves."""
    python_path, python_source, workspace_path, issue = discover_workspace_python()
    if issue:
        print(f"Workspace Python notice: {issue}")
    status = check_pillow_status(python_path, python_source, workspace_path, issue)
    print_pillow_status(status)
    if status.available:
        return status

    try:
        should_install = ask_yes_no(
            f"Install Pillow into {python_path} for image metadata verification?",
            "n",
        )
    except EOFError:
        print("Input ended at Pillow install prompt; continuing without Pillow.")
        return status
    if not should_install:
        print("Pillow install skipped; prompt generation will continue.")
        return status

    print(f"Installing Pillow with: {python_path} -m pip install Pillow")
    installed, install_issue = install_pillow(python_path)
    checked = check_pillow_status(python_path, python_source, workspace_path, issue)
    checked.install_attempted = True
    checked.install_succeeded = installed and checked.available
    if checked.install_succeeded:
        print_pillow_status(checked)
        return checked
    checked.message = install_issue or checked.message or "Pillow install did not verify"
    print(f"Pillow install did not verify: {checked.message}")
    return checked


def prompt_choice(
    prompt: str, choices: tuple[str, ...], default: str, allow_back: bool = False
) -> str:
    """Ask a question whose answer must be one of a fixed set of choices."""
    while True:
        answer = prompt_block(
            prompt,
            [("default", default), ("choices", " / ".join(choices))],
            format_prompt_controls(
                typed="type choice",
                allow_back=allow_back,
            ),
        ).lower()
        if handle_navigation_command(answer, allow_back):
            continue
        value = default if answer == "" else answer
        if value in choices:
            return value
        print("Choose one of the listed options.")


def prompt_yes_no_setting(prompt: str, default: str, allow_back: bool = False) -> str:
    """Ask for a yes/no setting and return the normalized text yes or no."""
    return (
        "yes"
        if ask_yes_no(prompt, "y" if is_enabled(default) else "n", allow_back=allow_back)
        else "no"
    )


def normalize_hex_color(value: str) -> str | None:
    """Return a normalized #RRGGBB color or None when the text is invalid."""
    cleaned = value.strip()
    if cleaned.startswith("#"):
        cleaned = cleaned[1:]
    if re.fullmatch(r"[0-9A-Fa-f]{6}", cleaned):
        return f"#{cleaned.upper()}"
    return None


def is_transparency_matte(value: str) -> bool:
    """Return True when the matte setting requests a real alpha channel."""
    return value.strip().lower() in {"transparency", "transparent", "true transparency"}


def matte_choice_label(value: str) -> str:
    """Describe the current matte or transparency setting for the prompt."""
    normalized_hex = normalize_hex_color(value)
    lowered = value.strip().lower()
    if lowered in {"pure white", "white"}:
        return "White"
    if lowered in {"pure black", "black"}:
        return "Black"
    if lowered in {"green", "chroma key green", GREEN_MATTE.lower()}:
        return f"Green ({GREEN_MATTE})"
    if normalized_hex:
        return normalized_hex
    if is_transparency_matte(value):
        return "Transparency"
    return value


def prompt_hex_color(allow_back: bool = True) -> str:
    """Ask for a real 6-digit hexadecimal color and normalize it."""
    while True:
        answer = prompt_block(
            "hexadecimal matte color",
            [("example", "#FFBB00 or FFBB00")],
            format_prompt_controls(
                typed="type exactly 6 hex digits, with optional #",
                allow_back=allow_back,
                allow_quit=True,
            ),
        )
        if handle_navigation_command(answer, allow_back):
            continue
        normalized = normalize_hex_color(answer)
        if normalized is not None:
            return normalized
        print("Enter exactly 6 hexadecimal digits, optionally prefixed with #, such as #FFBB00 or FFBB00.")


def ask_matte_or_alpha(default: str, allow_back: bool = True) -> str:
    """Ask how non-sky transparent areas should be represented."""
    print(
        "Non-sky layers need a matte or alpha choice. Recommendation: use a solid "
        "matte color because image LLMs often struggle to create proper PNG alpha channels."
    )
    while True:
        answer = prompt_block(
            "matte or transparency for this non-sky layer",
            [
                ("default", matte_choice_label(default)),
                ("1", "White"),
                ("2", "Black"),
                ("3", f"Green ({GREEN_MATTE})"),
                ("4", "Hexadecimal color"),
                ("5", "Transparency"),
            ],
            format_prompt_controls(
                typed="type 1-5",
                allow_back=allow_back,
                allow_quit=True,
            ),
        ).lower()
        if answer == "":
            normalized_default = normalize_hex_color(default)
            if normalized_default is not None:
                return normalized_default
            if is_transparency_matte(default):
                print("Transparency selected. Warning: image LLMs often fail to produce true PNG alpha channels.")
                return "true transparency"
            lowered = default.strip().lower()
            if lowered in {"pure white", "white"}:
                return "pure white"
            if lowered in {"pure black", "black"}:
                return "pure black"
            if lowered in {"green", "chroma key green", GREEN_MATTE.lower()}:
                return GREEN_MATTE
            return default
        if handle_navigation_command(answer, allow_back):
            continue
        if answer == "1":
            return "pure white"
        if answer == "2":
            return "pure black"
        if answer == "3":
            return GREEN_MATTE
        if answer == "4":
            return prompt_hex_color(allow_back=True)
        if answer == "5":
            print("Transparency selected. Warning: image LLMs often fail to produce true PNG alpha channels.")
            return "true transparency"
        print("Choose 1, 2, 3, 4, or 5.")


def ensure_output_folder_if_requested(output_folder: str) -> None:
    """Create the output folder only after the user explicitly agrees.

    If the folder already exists, nothing happens. This keeps folder creation in
    the script's ask-first permission tier.
    """
    folder = Path(output_folder)
    if folder.exists():
        return
    if ask_yes_no(f"Output folder does not exist: {folder}. Create it?", "n"):
        folder.mkdir(parents=True, exist_ok=True)
        print(f"Created output folder: {folder}")
    else:
        print("Output folder not created; the prompt footer will still show the target path.")


def walk_settings(
    settings: OrderedDict[str, str], history: list[HistoryEntry] | None = None
) -> tuple[OrderedDict[str, str], bool]:
    """Ask the user to review and optionally change every persistent setting.

    A copy of the settings is edited and returned with a boolean that tells the
    caller whether anything changed. `mode` is skipped here because it is
    already the first question of every run; its SETTINGS entry only remembers
    the last-used default. World and mood can reuse RUN HISTORY values when
    history exists because those are the persistent settings with useful per-run history.
    """
    history = history or []
    updated = OrderedDict(settings)
    editable_keys = [key for key in SETTING_KEYS if key != "mode"]
    print("Settings: press Enter to keep each default.")
    index = 0
    while index < len(editable_keys):
        key = editable_keys[index]
        try:
            if key == "groundline_pct":
                updated[key] = str(
                    prompt_int(
                        "groundline_pct",
                        updated[key],
                        minimum=0,
                        maximum=100,
                        allow_back=index > 0,
                    )
                )
            elif key == "copy_to_clipboard":
                updated[key] = prompt_yes_no_setting(
                    "copy_to_clipboard", updated[key], allow_back=index > 0
                )
            elif key == "backup_mode":
                updated[key] = prompt_choice(
                    "backup_mode", BACKUP_MODES, updated[key], allow_back=index > 0
                )
            elif key in {"world", "mood"} and field_history(history, key):
                previous = field_history(history, key)
                updated[key] = prompt_text_with_history(
                    key,
                    updated[key],
                    previous,
                    default_source_label(updated[key], previous, "current setting"),
                    DEFAULT_SETTINGS[key],
                    allow_back=index > 0,
                )
            else:
                updated[key] = prompt_text(key, updated[key], allow_back=index > 0)
        except GoBack:
            index = max(0, index - 1)
            continue
        index += 1
    return updated, updated != settings

__all__ = tuple(name for name in globals() if not name.startswith("__"))
