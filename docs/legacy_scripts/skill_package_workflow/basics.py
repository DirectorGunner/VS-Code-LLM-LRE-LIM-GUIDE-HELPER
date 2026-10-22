"""Bounded skill package prompt functions."""

from __future__ import annotations

from skill_package_prompt_base import (
    ASSIST_MODES,
    BACKUP_MODES,
    BUILD_INTENTS,
    DEFAULT_BUILD_INTENT,
    DEFAULT_MEMORY_FILE_POLICY,
    DEFAULT_PARALLELISM,
    DEFAULT_SETTINGS,
    DEFAULT_SKILL_CATEGORY,
    DEFAULT_SKILL_SLUG,
    DEFAULT_SOURCE_LICENSE,
    DEFAULT_SUBAGENT_REVIEW_POLICY,
    DEFAULT_TARGET_AGENTS,
    DEVLOG_MARKER,
    DRAFTS_MARKER,
    HISTORY_MARKER,
    LOG_PATH,
    MEMORY_FILE_POLICIES,
    MODES,
    OrderedDict,
    PARALLELISM_MODES,
    Path,
    QuitRequested,
    TOOL_ROOT,
    RISK_LEVELS,
    SESSIONS_MARKER,
    SETTINGS_MARKER,
    SETTING_KEYS,
    SKILL_CATEGORY_VALUES,
    SOURCE_LICENSES,
    SUBAGENT_REVIEW_POLICIES,
    TARGET_AGENTS,
    base64,
    json,
    os,
    re,
)
from skill_package_prompt_support import (
    ALLOWED_HISTORY_KEYS,
    RUN_DEFAULTS,
    RunEntry,
    SCALAR_FIELDS,
    SessionEntry,
    SourceEntry,
)
def normalize_spaces(value: str) -> str:
    """Collapse repeated whitespace into single spaces."""
    return " ".join(value.split())


def clean_for_log(value: str) -> str:
    """Make user-entered text safe for the pipe-delimited scalar log format.

    " | " is the field separator and square brackets would look like unresolved
    placeholders in the finished prompt, so both are neutralized.
    """
    return normalize_spaces(value).replace(" | ", " / ").replace("[", "(").replace("]", ")")


def is_enabled(value: str) -> bool:
    """Interpret a yes/no style setting as a Python boolean."""
    return value.strip().lower() in {"yes", "y", "true", "1", "on"}


def is_yes_no(value: str) -> bool:
    """Return True when text is an accepted yes/no setting value."""
    return value.strip().lower() in {"yes", "y", "no", "n", "true", "false", "1", "0", "on", "off"}


def read_line(prompt: str) -> str:
    """Read one input line, raising QuitRequested for a prefixed quit command."""
    answer = input(prompt)
    if answer.strip().lower() in {":q", ":quit"}:
        raise QuitRequested
    return answer


def make_root_hash() -> str:
    """Generate a short, unique session root hash (8 hex characters)."""
    return os.urandom(4).hex()


def slugify(value: str) -> str:
    """Turn arbitrary text into a kebab-case slug candidate."""
    lowered = value.strip().lower()
    cleaned = re.sub(r"[^a-z0-9]+", "-", lowered).strip("-")
    return cleaned or DEFAULT_SKILL_SLUG


def resolve_local_path(value: str) -> Path:
    """Resolve a possibly-relative path against the repo root."""
    path = Path(value.strip())
    return path if path.is_absolute() else TOOL_ROOT / path


def abs_repo_path(rel: str) -> str:
    """Resolve a repo-relative location to an absolute, POSIX-style string for the prompt.

    Paths are DECLARED relative in the script; the generated prompt always shows them resolved
    to absolute. POSIX separators (forward slashes) keep the output cross-platform and keep the
    verifier's path substrings valid on every OS.
    """
    return resolve_local_path(rel).resolve().as_posix()


def local_path_exists(value: str) -> bool:
    """Return True when a local/relative path resolves to something on disk."""
    if not value.strip():
        return False
    try:
        return resolve_local_path(value).exists()
    except (OSError, ValueError, RuntimeError):
        return False


# A source bigger than this likely cannot be digested in one reference without
# straining the agent's context; warn and nudge the split-by-topic behavior.
SOURCE_SIZE_WARN_BYTES = 200_000

# A local PDF with more pages than this (or with an unknown page count) is treated
# as a large, multi-batch ingestion that warrants a resumable progress ledger in
# the generated prompt. URL sources always warrant the ledger regardless of size.
LEDGER_PAGE_THRESHOLD = 10


def _coerce_page_count(value: object) -> int:
    """Return a non-negative int page count, tolerating strings/None/garbage (0 = unknown)."""
    try:
        pages = int(str(value).strip())
    except (TypeError, ValueError):
        return 0
    return pages if pages > 0 else 0


def warn_if_large_source(value: str) -> None:
    """Print a non-blocking warning when a local/pre-fetched source file is large."""
    try:
        size = resolve_local_path(value).stat().st_size
    except (OSError, ValueError, RuntimeError):
        return
    if size > SOURCE_SIZE_WARN_BYTES:
        print(
            f"  Note: this source is large (~{size // 1024} KB). The generated prompt organizes "
            "references by topic, so expect it to be split across several focused files, not one."
        )


def source_is_large(src: "SourceEntry") -> bool:
    """Return True when a source is big enough to warrant agent parallelism.

    URL doc-sites, PDFs over LEDGER_PAGE_THRESHOLD pages (or with an unknown count), and local files
    larger than SOURCE_SIZE_WARN_BYTES all qualify.
    """
    if src.is_url():
        return True
    if src.is_pdf():
        return src.approx_pages == 0 or src.approx_pages > LEDGER_PAGE_THRESHOLD
    try:
        return resolve_local_path(src.location).stat().st_size > SOURCE_SIZE_WARN_BYTES
    except (OSError, ValueError, RuntimeError):
        return False


def any_large_source(sources: list) -> bool:
    """Return True when at least one registered source is large (see source_is_large)."""
    return any(source_is_large(s) for s in sources)


def skill_dir_exists(slug: str) -> bool:
    """Return True when `.agents/skills/<slug>/` already exists in the repo."""
    try:
        return (TOOL_ROOT / ".agents" / "skills" / slug).is_dir()
    except (OSError, ValueError):
        return False


def memory_paths() -> tuple[str, str]:
    """Return absolute, POSIX-style paths to the repo's AGENTS.md and CLAUDE.md."""
    return abs_repo_path("AGENTS.md"), abs_repo_path("CLAUDE.md")


# ---- Source registry serialization ------------------------------------------
def encode_sources(sources: list) -> str:
    """Encode a list of SourceEntry objects as a base64 JSON string.

    Base64 keeps the value on one line with no " | " or brackets, so it never
    corrupts the pipe-delimited log format and round-trips exactly.
    """
    payload = [src.to_dict() for src in sources]
    raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    return base64.b64encode(raw).decode("ascii")


def decode_sources(value: str) -> list:
    """Decode a base64 JSON sources string into SourceEntry objects.

    Tolerant: returns an empty list on any decode/parse error so an older or
    corrupt line never crashes the reader.
    """
    text = value.strip()
    if not text:
        return []
    try:
        raw = base64.b64decode(text.encode("ascii"), validate=True)
        data = json.loads(raw.decode("utf-8"))
    except (ValueError, json.JSONDecodeError):
        return []
    if not isinstance(data, list):
        return []
    return [SourceEntry.from_dict(item) for item in data if isinstance(item, dict)]


def default_seed_sources() -> list:
    """Return the editable default source registry.

    The repo-root Kaizen System document (a local file that exists) plus the two
    official provider skill docs (URLs the executing agent fetches). All three
    are usable, so a first run can emit immediately.
    """
    return [
        SourceEntry(
            label="Kaizen System",
            stype="local-file",
            location="docs/KAIZEN_SYSTEM.md",
            priority="high",
            trust="official",
            intended_use="the SAVMI operating model the skill and its docs should follow",
        ),
        SourceEntry(
            label="Claude skills documentation",
            stype="official-docs",
            location="https://code.claude.com/docs/en/skills",
            priority="high",
            trust="official",
            intended_use="skill format, frontmatter, and authoring rules for Claude",
        ),
        SourceEntry(
            label="Codex skills documentation",
            stype="official-docs",
            location="https://developers.openai.com/codex/skills",
            priority="high",
            trust="official",
            intended_use="skill discovery and format for Codex",
        ),
    ]


# ---- Session line format/parse ----------------------------------------------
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


# ---- Log read / write -------------------------------------------------------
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

    Returns settings, parsed history, parsed sessions, per-session drafts
    (latest answers keyed by session root), the raw development-log lines
    (preserved verbatim so they round-trip), recoverable parse issues, and a
    first-run flag telling main whether to create an initial log. Parsing is
    lenient by design and never raises on older or foreign lines.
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
    """Convert one RUN HISTORY/DRAFT line into a RunEntry, or None if malformed.

    Tolerant by design: any line whose keys are a subset of the known keys
    parses, with missing scalar fields backfilled to empty and sources backfilled
    to an empty list. Lines with unknown keys, or an invalid mode/risk, are
    rejected so they can be re-recorded cleanly.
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

    if not set(values).issubset(ALLOWED_HISTORY_KEYS):
        return None
    if values.get("mode") not in MODES:
        return None
    if values.get("risk") not in RISK_LEVELS:
        return None

    scalar = {attr: values.get(key, "") for key, attr in SCALAR_FIELDS.items()}
    for attr, default in RUN_DEFAULTS.items():
        if not scalar.get(attr):
            scalar[attr] = default
    if scalar["target_agents"] not in TARGET_AGENTS:
        scalar["target_agents"] = DEFAULT_TARGET_AGENTS
    if scalar["skill_category"] not in SKILL_CATEGORY_VALUES:
        scalar["skill_category"] = DEFAULT_SKILL_CATEGORY
    if scalar["source_license"] not in SOURCE_LICENSES:
        scalar["source_license"] = DEFAULT_SOURCE_LICENSE
    if scalar["build_intent"] not in BUILD_INTENTS:
        scalar["build_intent"] = DEFAULT_BUILD_INTENT
    if scalar["parallelism"] not in PARALLELISM_MODES:
        scalar["parallelism"] = DEFAULT_PARALLELISM
    if scalar["memory_file_policy"] not in MEMORY_FILE_POLICIES:
        scalar["memory_file_policy"] = DEFAULT_MEMORY_FILE_POLICY
    if scalar["subagent_review_policy"] not in SUBAGENT_REVIEW_POLICIES:
        scalar["subagent_review_policy"] = DEFAULT_SUBAGENT_REVIEW_POLICY
    sources = decode_sources(values.get("sources", ""))
    return RunEntry(timestamp=match.group("timestamp"), sources=sources, **scalar)


def format_history_entry(entry: RunEntry) -> str:
    """Format one RunEntry for the history/drafts zone (scalars + base64 sources)."""
    parts = [f"{key}={getattr(entry, attr)}" for key, attr in SCALAR_FIELDS.items()]
    parts.append(f"sources={encode_sources(entry.sources)}")
    return f"[{entry.timestamp}] " + " | ".join(parts)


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
    tmp_path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    os.replace(tmp_path, LOG_PATH)


def sources_log_summary(sources: list) -> str:
    """Return a compact, single-line JSON summary of sources for the dev log."""
    compact = [
        {
            "label": src.label,
            "type": src.stype,
            "location": src.location,
            "usable": src.is_usable(),
        }
        for src in sources
    ]
    return json.dumps(compact, ensure_ascii=False)


def format_devlog_lines(
    run_number: int, run: RunEntry, assist_on: bool, events: list[str]
) -> list[str]:
    """Format one run's development-log block (header + indented event bullets).

    Records decisions, actions, and the source registry only - never prompt
    text. The source registry is user data and safe to log.
    """
    header = (
        f"[{run.timestamp}] run {run_number} | session={run.session} | mode={run.mode} | "
        f"target={run.target_agents} | assist={'on' if assist_on else 'off'}"
    )
    bullets = [f"  - {event}" for event in events]
    bullets.append(f"  - sources={sources_log_summary(run.sources)}")
    return [header] + bullets


__all__ = tuple(name for name in globals() if not name.startswith("__"))
