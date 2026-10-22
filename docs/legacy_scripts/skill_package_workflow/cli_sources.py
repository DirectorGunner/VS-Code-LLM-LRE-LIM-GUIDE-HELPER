"""Bounded skill package prompt functions."""

from __future__ import annotations

from .basics import (
    default_seed_sources,
    is_enabled,
    local_path_exists,
    resolve_local_path,
)
from .cli import (
    latest_run_for_session,
    resolve_existing_session,
)
from .prompts import (
    ask_yes_no,
)
from skill_package_prompt_base import (
    CLOSING_MARKER,
    CliError,
    OPENING_MARKER,
    OrderedDict,
    PRIORITIES,
    QuitRequested,
    SOURCE_TYPES,
    TRUST_LEVELS,
    ctypes,
    datetime,
    json,
    os,
    subprocess,
    sys,
    wintypes,
    Path,
    argparse,
)
from skill_package_prompt_support import (
    RUN_DEFAULTS,
    SourceEntry,
    RunEntry,
    SessionEntry,
)
CLI_RUN_FIELD_MAP = OrderedDict(
    (
        ("skill_name", "skill_name"),
        ("skill_slug", "skill_slug"),
        ("skill_purpose", "skill_purpose"),
        ("skill_category", "skill_category"),
        ("target_agents", "target_agents"),
        ("trigger_conditions", "trigger_conditions"),
        ("example_tasks", "example_tasks"),
        ("negative_triggers", "negative_triggers"),
        ("user_workflow", "user_workflow"),
        ("files_to_generate", "files_to_generate"),
        ("doc_depth", "doc_depth"),
        ("verification_requirements", "verification_requirements"),
        ("known_gotchas", "known_gotchas"),
        ("quality_rubric", "quality_rubric"),
        ("observation_method", "observation_method"),
        ("privacy_constraints", "privacy_constraints"),
        ("out_of_scope", "out_of_scope"),
        ("risk_level", "risk_level"),
        ("source_license", "source_license"),
        ("build_intent", "build_intent"),
        ("parallelism", "parallelism"),
        ("memory_file_policy", "memory_file_policy"),
        ("subagent_review_policy", "subagent_review_policy"),
    )
)


def cli_default_values(fallback: RunEntry | None) -> dict[str, str]:
    """Return run-field defaults for noninteractive generation."""
    defaults = dict(RUN_DEFAULTS)
    if fallback is None:
        return defaults
    for attr in defaults:
        value = getattr(fallback, attr, "")
        if value:
            defaults[attr] = value
    return defaults


def cli_sources_supplied(args: argparse.Namespace) -> bool:
    """Return True when CLI source inputs were supplied."""
    return bool(getattr(args, "sources_file", None) or getattr(args, "source", []))


def resolve_sources_for_cli(
    args: argparse.Namespace,
    sessions: list[SessionEntry],
    drafts: dict[str, RunEntry],
    history: list[RunEntry],
) -> list[SourceEntry]:
    """Resolve explicit CLI sources, selected-session sources, or built-in seeds in that order."""
    if cli_sources_supplied(args):
        sources = []
        if getattr(args, "sources_file", None):
            sources.extend(load_sources_file(args.sources_file))
        for spec in getattr(args, "source", []):
            sources.append(parse_source_spec(spec))
        return sources
    if getattr(args, "session", None):
        session = resolve_existing_session(args.session, sessions)
        run = drafts.get(session.root) or latest_run_for_session(session.root, history)
        if run and run.sources:
            return [SourceEntry.from_dict(src.to_dict()) for src in run.sources]
    return default_seed_sources()


def load_sources_file(path_value: str) -> list[SourceEntry]:
    """Load SourceEntry objects from a JSON file."""
    path = resolve_local_path(path_value)
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except OSError as exc:
        raise CliError(f"could not read sources file {path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise CliError(f"sources file is not valid JSON: {exc}") from exc
    if isinstance(data, dict) and "sources" in data:
        data = data["sources"]
    if not isinstance(data, list):
        raise CliError("sources file must contain a JSON array or an object with a 'sources' array")
    sources = []
    for index, item in enumerate(data, start=1):
        if not isinstance(item, dict):
            raise CliError(f"source entry #{index} must be a JSON object, got {type(item).__name__}")
        sources.append(SourceEntry.from_dict(item))
    return sources


def parse_source_spec(spec: str) -> SourceEntry:
    """Parse one semicolon-separated key=value source spec."""
    values: dict[str, str] = {}
    for chunk in spec.split(";"):
        part = chunk.strip()
        if not part:
            continue
        if "=" not in part:
            raise CliError(f"source part lacks '=': {part}")
        key, value = part.split("=", 1)
        canonical = normalize_source_key(key)
        if canonical in values:
            raise CliError(f"duplicate source key: {key}")
        values[canonical] = value.strip()
    if "stype" not in values:
        values["stype"] = "note"
    return SourceEntry.from_dict(values)


def normalize_source_key(key: str) -> str:
    """Normalize a CLI source key to a SourceEntry field name."""
    normalized = key.strip().lower().replace("-", "_")
    aliases = {
        "type": "stype",
        "source_type": "stype",
        "use": "intended_use",
        "intended": "intended_use",
        "content": "content_path",
        "content_file": "content_path",
        "pages": "approx_pages",
    }
    normalized = aliases.get(normalized, normalized)
    allowed = set(SourceEntry.__dataclass_fields__)
    if normalized not in allowed:
        raise CliError(f"unknown source key: {key}")
    return normalized


def validate_sources(sources: list[SourceEntry]) -> None:
    """Validate a source registry for CLI use."""
    if not sources:
        raise CliError("source registry is empty")
    errors: list[str] = []
    for index, src in enumerate(sources, start=1):
        label = src.label or f"source {index}"
        if not src.label:
            errors.append(f"{label}: label is required")
        if not src.location:
            errors.append(f"{label}: location is required")
        if src.stype not in SOURCE_TYPES:
            errors.append(f"{label}: type must be one of {', '.join(SOURCE_TYPES)}")
        if src.priority not in PRIORITIES:
            errors.append(f"{label}: priority must be one of {', '.join(PRIORITIES)}")
        if src.trust not in TRUST_LEVELS:
            errors.append(f"{label}: trust must be one of {', '.join(TRUST_LEVELS)}")
        if src.content_path and not local_path_exists(src.content_path):
            errors.append(f"{label}: content_path not found: {src.content_path}")
        if not src.is_usable():
            errors.append(f"{label}: local source path not found: {src.location}")
    if errors:
        raise CliError("; ".join(errors))


def source_schema_text() -> str:
    """Return the JSON source-registry schema and an example."""
    example = [
        OrderedDict(
            (
                ("label", "Claude skills documentation"),
                ("stype", "official-docs"),
                ("location", "https://code.claude.com/docs/en/skills"),
                ("priority", "high"),
                ("trust", "official"),
                ("intended_use", "skill format and authoring rules"),
                ("content_path", ""),
                ("approx_pages", 0),
            )
        )
    ]
    return json.dumps({"sources": example}, indent=2)


def emit_cli_output(settings: OrderedDict[str, str], output: str, args: argparse.Namespace) -> None:
    """Emit prompt output for noninteractive commands without prompting."""
    payload = clipboard_payload(output)
    rendered = payload if getattr(args, "raw", False) else output
    if is_enabled(settings["copy_to_clipboard"]):
        copied, message = copy_to_clipboard(payload)
        if copied:
            print("Copied generated prompt to clipboard.")
        else:
            print(f"Clipboard copy skipped: {message}.")
    if getattr(args, "output", None):
        path = resolve_local_path(args.output)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(rendered + "\n", encoding="utf-8", newline="\n")
        print(f"Wrote output: {path}")
    print(rendered)


def save_cli_backup(settings: OrderedDict[str, str], output: str, run: RunEntry) -> Path | None:
    """Save a noninteractive backup only when backup_mode is always."""
    if settings["backup_mode"] != "always":
        return None
    folder = resolve_local_path(settings["backup_folder"])
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / backup_filename(run)
    path.write_text(clipboard_payload(output) + "\n", encoding="utf-8", newline="\n")
    print(f"Saved prompt backup: {path}")
    return path


# ---- Clipboard, backup, deps, exit, emit ------------------------------------
def _copy_to_clipboard_posix(text: str) -> tuple[bool, str]:
    """Copy text via the first available CLI clipboard tool on macOS/Linux.

    Tries pbcopy on macOS; wl-copy / xclip / xsel on other Unixes. Returns
    (True, "") on success, else (False, reason) so the caller's printed fallback
    still lets the user copy manually.
    """
    if sys.platform == "darwin":
        candidates = (["pbcopy"],)
    else:
        candidates = (
            ["wl-copy"],
            ["xclip", "-selection", "clipboard"],
            ["xsel", "--clipboard", "--input"],
        )
    last = "no clipboard tool found (tried pbcopy/wl-copy/xclip/xsel)"
    for cmd in candidates:
        try:
            proc = subprocess.run(cmd, input=text.encode("utf-8"), timeout=10)
        except (OSError, subprocess.SubprocessError) as exc:
            last = f"{cmd[0]} unavailable ({exc})"
            continue
        if proc.returncode == 0:
            return True, ""
        last = f"{cmd[0]} exited {proc.returncode}"
    return False, last


def copy_to_clipboard(text: str) -> tuple[bool, str]:
    """Copy text cross-platform; Windows transfers HGLOBAL ownership after SetClipboardData succeeds."""
    if os.name != "nt":
        return _copy_to_clipboard_posix(text)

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


def backup_filename(run: RunEntry, timestamp: datetime | None = None) -> str:
    """Build the timestamped Markdown backup file name from the run."""
    stamp = (timestamp or datetime.now()).strftime("%Y%m%d-%H%M%S")
    return f"{stamp}-skill-{run.skill_slug}.md"


def save_prompt_backup(settings: OrderedDict[str, str], prompt_text_value: str, run: RunEntry) -> Path | None:
    """Optionally save the prompt backup based on the backup_mode setting."""
    backup_mode = settings["backup_mode"]
    if backup_mode == "never":
        return None
    folder = resolve_local_path(settings["backup_folder"])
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
    except (EOFError, QuitRequested):
        print("\nBackup skipped.")
        return None
    path = folder / backup_filename(run)
    path.write_text(prompt_text_value + "\n", encoding="utf-8", newline="\n")
    print(f"Saved prompt backup: {path}")
    return path

__all__ = tuple(name for name in globals() if not name.startswith("__"))
