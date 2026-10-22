"""Bounded script prompt functions."""

from __future__ import annotations

from script_prompt_base import (
    ASSIST_MODES,
    BACKUP_MODES,
    DEFAULT_SETTINGS,
    DEVLOG_MARKER,
    DRAFTS_MARKER,
    HISTORY_MARKER,
    LOG_PATH,
    MODES,
    OrderedDict,
    QuitRequested,
    RISK_LEVELS,
    SESSIONS_MARKER,
    SETTINGS_MARKER,
    SETTING_KEYS,
    os,
    re,
)
from script_prompt_support import (
    HISTORY_FIELDS,
    RunEntry,
    SessionEntry,
)
def memory_file_for(llm_name: str) -> str:
    """Return the repo memory file an extension follows (Claude vs Codex)."""
    return "CLAUDE.md" if llm_name.strip().lower().startswith("claude") else "AGENTS.md"


def normalize_spaces(value: str) -> str:
    """Collapse repeated whitespace into single spaces."""
    return " ".join(value.split())


def clean_for_log(value: str) -> str:
    """Make user-entered text safe for the simple pipe-delimited log format.

    " | " is the history field separator and square brackets would look like
    unresolved placeholders in the finished prompt, so both are neutralized. Filesystem paths must
    bypass this destructive normalization because brackets are legal path characters.
    """
    return normalize_spaces(value).replace(" | ", " / ").replace("[", "(").replace("]", ")")


def is_enabled(value: str) -> bool:
    """Interpret a yes/no style setting as a Python boolean."""
    return value.strip().lower() in {"yes", "y", "true", "1", "on"}


def is_yes_no(value: str) -> bool:
    """Return True when text is an accepted yes/no setting value."""
    return value.strip().lower() in {"yes", "y", "no", "n", "true", "false", "1", "0", "on", "off"}


def read_line(prompt: str) -> str:
    """Read one input line, raising QuitRequested when the user types q/quit."""
    answer = input(prompt)
    if answer.strip().lower() in {"q", "quit"}:
        raise QuitRequested
    return answer


def make_root_hash() -> str:
    """Generate a short, unique session root hash (8 hex characters)."""
    return os.urandom(4).hex()


def format_session_line(session: SessionEntry) -> str:
    """Format one SessionEntry for the SESSIONS zone."""
    return f"[{session.created}] root={session.root} | name={session.name}"


def parse_session_line(line: str) -> SessionEntry | None:
    """Parse one SESSIONS line into a SessionEntry, or None if malformed."""
    match = re.match(r"^\[(?P<created>[^\]]+)\]\s+(?P<body>.+)$", line.strip())
    if not match:
        return None
    values: dict[str, str] = {}
    for part in match.group("body").split(" | "):
        if "=" not in part:
            return None
        key, value = part.split("=", 1)
        values[key.strip()] = value.strip()
    if not values.get("root"):
        return None
    return SessionEntry(created=match.group("created"), root=values["root"], name=values.get("name", ""))


def read_log() -> tuple[
    OrderedDict[str, str],
    list[RunEntry],
    list[SessionEntry],
    "dict[str, RunEntry]",
    list[str],
    list[str],
    bool,
]:
    """Read settings, sessions, drafts, run history, and the development log.

    Returns settings, parsed history, parsed sessions, the per-session drafts
    (latest answers keyed by session root), the raw development-log lines
    (preserved verbatim so they round-trip), recoverable parse issues, and a
    first-run flag that tells main whether to create an initial log.
    """
    settings = OrderedDict(DEFAULT_SETTINGS)
    history: list[RunEntry] = []
    sessions: list[SessionEntry] = []
    drafts: dict[str, RunEntry] = {}
    devlog: list[str] = []
    issues: list[str] = []

    if not LOG_PATH.exists():
        return settings, history, sessions, drafts, devlog, issues, True

    try:
        lines = LOG_PATH.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        issues.append(f"could not read log ({exc}); using built-in defaults")
        return settings, history, sessions, drafts, devlog, issues, False

    zone = None
    seen_settings: set[str] = set()
    for line_number, raw_line in enumerate(lines, start=1):
        line = raw_line.strip()
        if line == SETTINGS_MARKER:
            zone = "settings"
            continue
        if line == SESSIONS_MARKER:
            zone = "sessions"
            continue
        if line == DRAFTS_MARKER:
            zone = "drafts"
            continue
        if line == HISTORY_MARKER:
            zone = "history"
            continue
        if line == DEVLOG_MARKER:
            zone = "devlog"
            continue
        if zone == "devlog":
            devlog.append(raw_line)
            continue
        if not line or line.startswith("#"):
            continue
        if zone == "sessions":
            parsed_session = parse_session_line(raw_line)
            if parsed_session is None:
                issues.append(f"session line {line_number} ignored")
            else:
                sessions.append(parsed_session)
            continue
        if zone == "drafts":
            parsed_draft = parse_history_line(raw_line)
            if parsed_draft is None or not parsed_draft.session:
                issues.append(f"draft line {line_number} ignored")
            else:
                drafts[parsed_draft.session] = parsed_draft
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
            if key == "mode" and value not in MODES:
                issues.append(f"mode on line {line_number} reset to default")
                continue
            if key == "assist_mode" and value not in ASSIST_MODES:
                issues.append(f"assist_mode on line {line_number} reset to default")
                continue
            if key == "copy_to_clipboard" and not is_yes_no(value):
                issues.append(f"copy_to_clipboard on line {line_number} reset to default")
                continue
            if key == "backup_mode" and value not in BACKUP_MODES:
                issues.append(f"backup_mode on line {line_number} reset to default")
                continue
            if not value:
                issues.append(f"{key} on line {line_number} reset to default")
                continue
            settings[key] = value
            seen_settings.add(key)
        elif zone == "history":
            parsed = parse_history_line(raw_line)
            if parsed is None:
                issues.append(f"history line {line_number} ignored")
            else:
                history.append(parsed)
        else:
            issues.append(f"line {line_number} outside a known zone ignored")

    for key in SETTING_KEYS:
        if key not in seen_settings:
            issues.append(f"{key} missing; using built-in default")

    return settings, history, sessions, drafts, devlog, issues, False


def parse_history_line(line: str) -> RunEntry | None:
    """Convert one RUN HISTORY line into a RunEntry object.

    Tolerant by design: any line whose keys are a subset of the known field
    keys parses, with missing fields backfilled to empty. This keeps older
    logs (written before newer fields existed) working. Lines with unknown
    keys, or an invalid mode/risk, are rejected.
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

    if not set(values).issubset(set(HISTORY_FIELDS)):
        return None
    if values.get("mode") not in MODES:
        return None
    if values.get("risk") not in RISK_LEVELS:
        return None

    fields = {attr: values.get(key, "") for key, attr in HISTORY_FIELDS.items()}
    return RunEntry(timestamp=match.group("timestamp"), **fields)


def write_log(
    settings: OrderedDict[str, str],
    history: list[RunEntry],
    sessions: list[SessionEntry],
    drafts: "dict[str, RunEntry]",
    devlog: list[str],
) -> None:
    """Write settings, sessions, drafts, history, and the dev log atomically."""
    lines = [SETTINGS_MARKER]
    for key in SETTING_KEYS:
        lines.append(f"{key} = {settings[key]}")
    lines.append(SESSIONS_MARKER)
    for session in sessions:
        lines.append(format_session_line(session))
    lines.append(DRAFTS_MARKER)
    for entry in drafts.values():
        lines.append(format_history_entry(entry))
    lines.append(HISTORY_MARKER)
    for entry in history:
        lines.append(format_history_entry(entry))
    lines.append(DEVLOG_MARKER)
    lines.extend(devlog)

    tmp_path = LOG_PATH.with_name(LOG_PATH.name + ".tmp")
    try:
        tmp_path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
        os.replace(tmp_path, LOG_PATH)
    except OSError:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def format_history_entry(entry: RunEntry) -> str:
    """Format one RunEntry for the append-only history zone."""
    body = " | ".join(
        f"{key}={getattr(entry, attr)}" for key, attr in HISTORY_FIELDS.items()
    )
    return f"[{entry.timestamp}] {body}"


def format_devlog_lines(
    run_number: int, run: RunEntry, assist_on: bool, target_tag: str, events: list[str]
) -> list[str]:
    """Format one run's development-log block (header + indented event bullets).

    Records decisions and actions only; never prompt text. It references the
    archive path (extension) or notes the run was not archived (online).
    """
    header = (
        f"[{run.timestamp}] run {run_number} | session={run.session} | mode={run.mode} | "
        f"target={target_tag} | assist={'on' if assist_on else 'off'}"
    )
    return [header] + [f"  - {event}" for event in events]



__all__ = tuple(name for name in globals() if not name.startswith("__"))
