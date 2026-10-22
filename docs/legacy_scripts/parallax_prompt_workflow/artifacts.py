"""Bounded parallax prompt functions."""

from __future__ import annotations

from .history import (
    asset_family_version,
    image_family_paths,
)
from .log import (
    UserQuit,
)
from .prompting import (
    ask_yes_no,
)
from .workspace import (
    pillow_workflow_line,
)
from parallax_prompt_support import (
    Path,
    TOOL_ROOT,
    SCRIPT_STEM,
    WORKFLOW_TEMPLATE,
    hashlib,
    os,
    re,
    sys,
    HistoryEntry,
    OrderedDict,
    PillowStatus,
)
def filename_stamp(timestamp: str) -> str:
    """Convert a history timestamp into a filename-safe stamp.

    "2026-06-12 14:10" becomes "20260612-1410". Deriving the stamp from the
    stored run timestamp keeps workflow filenames reproducible when `last`
    rebuilds a previous prompt.
    """
    return timestamp.replace("-", "").replace(":", "").replace(" ", "-")


def filename_date(timestamp: str) -> str:
    """Convert a history timestamp into a compact YYYYMMDD filename date."""
    match = re.match(r"^(\d{4})-(\d{2})-(\d{2})", timestamp.strip())
    if match:
        return "".join(match.groups())
    digits = re.sub(r"\D+", "", timestamp)
    if len(digits) >= 8:
        return digits[:8]
    if timestamp not in WARNED_BAD_FILENAME_TIMESTAMPS:
        WARNED_BAD_FILENAME_TIMESTAMPS.add(timestamp)
        print(f"Warning: malformed history timestamp {timestamp!r}; using 00000000 in filenames.", file=sys.stderr)
    return "00000000"


WARNED_BAD_FILENAME_TIMESTAMPS: set[str] = set()


FILENAME_STOPWORDS = {
    "a",
    "an",
    "and",
    "at",
    "for",
    "from",
    "in",
    "into",
    "of",
    "on",
    "or",
    "the",
    "to",
    "with",
}


def first_slug_word(value: str, skip_stopwords: bool = False, fallback: str = "asset") -> str:
    """Return a lowercase filename-safe first word from a descriptive value."""
    for match in re.finditer(r"[A-Za-z0-9]+", value):
        word = match.group(0).lower()
        if skip_stopwords and word in FILENAME_STOPWORDS:
            continue
        return word
    return fallback


def layer_slug(layer: str) -> str:
    """Return the filename-safe layer tag for a parallax layer name."""
    slug = re.sub(r"[^A-Za-z0-9]+", "_", layer.strip().lower()).strip("_")
    return slug or "layer"


def artifact_hash(run: HistoryEntry) -> str:
    """Return the root continue-session hash used to group artifact filenames."""
    explicit_hash = run.root_id or run.session_id
    if explicit_hash:
        cleaned = re.sub(r"[^A-Za-z0-9]+", "", explicit_hash).lower()
        if cleaned:
            return cleaned
    identity = "|".join(
        (
            run.timestamp,
            run.mode,
            run.layer,
            run.world,
            run.mood,
            run.must_contain,
            run.nice_to_have,
            str(run.panels_planned),
            str(run.panel_number),
        )
    )
    return hashlib.sha1(identity.encode("utf-8")).hexdigest()[:8]


def asset_filename(run: HistoryEntry, panel_number: int | None = None) -> str:
    """Build the descriptive production image filename for a run."""
    number = panel_number if panel_number is not None else run.panel_number
    world_word = first_slug_word(run.world, skip_stopwords=True, fallback="world")
    mood_word = first_slug_word(run.mood, fallback="mood")
    return (
        f"{artifact_hash(run)}-{world_word}-{mood_word}_{layer_slug(run.layer)}_"
        f"{panel_tag(run, number)}_"
        f"{filename_date(run.timestamp)}.png"
    )


def panel_tag(run: HistoryEntry, panel_number: int | None = None) -> str:
    """Return the panel position tag shared by all run artifact filenames."""
    number = panel_number if panel_number is not None else run.panel_number
    return f"panel{number:02d}-of-{run.panels_planned:02d}"


def prompt_artifact_filename(
    run: HistoryEntry, source: str, label: str = "", results: bool = False
) -> str:
    """Build a prompt or result-log filename tagged by layer and source."""
    suffix = f"-{label}" if label else ""
    result_suffix = "-results" if results else ""
    return (
        f"{artifact_hash(run)}-{filename_date(run.timestamp)}-{SCRIPT_STEM}_"
        f"{layer_slug(run.layer)}_{panel_tag(run)}_{source}{suffix}{result_suffix}.md"
    )


def absolute_artifact_path(folder: str, filename: str) -> Path:
    """Resolve an artifact filename to an absolute path without hard-coded roots."""
    return (absolute_artifact_folder(folder) / filename).resolve()


def absolute_artifact_folder(folder: str) -> Path:
    """Resolve a configured artifact folder to an absolute local path."""
    folder_path = Path(folder)
    if folder_path.is_absolute():
        return folder_path.resolve()
    return (TOOL_ROOT / folder_path).resolve()


def artifact_paths(folder: str, filename: str) -> tuple[str, str]:
    """Return repo-relative and absolute paths for one generated artifact."""
    relative = join_repo_relative_path(folder, filename)
    absolute = str(absolute_artifact_path(folder, filename))
    return relative, absolute


def non_overwriting_path(path: Path, content: str) -> tuple[Path, bool, str]:
    """Choose a Markdown path without replacing existing different content.

    Returns the selected path, whether the caller should write content there,
    and a short status label: new, identical, versioned, or versioned-identical. Version numbers use
    at least two digits and may reach 999; exhaustion raises RuntimeError.
    """
    if not path.exists():
        return path, True, "new"
    try:
        if path.read_text(encoding="utf-8") == content:
            return path, False, "identical"
    except OSError:
        pass

    for version in range(2, 1000):
        candidate = path.with_name(f"{path.stem}-v{version:02d}{path.suffix}")
        if not candidate.exists():
            return candidate, True, "versioned"
        try:
            if candidate.read_text(encoding="utf-8") == content:
                return candidate, False, "versioned-identical"
        except OSError:
            continue

    raise RuntimeError(f"could not find a non-overwriting filename for {path}")


def save_text_without_overwrite(path: Path, content: str, label: str) -> Path:
    """Save non-empty text without overwriting different content, then verify a non-empty file."""
    target, should_write, status = non_overwriting_path(path, content)
    if should_write:
        target.write_text(content, encoding="utf-8", newline="\n")
        print(f"Saved {label}: {target}")
    else:
        print(f"{label.capitalize()} already exists with the same content: {target}")
    if not target.exists() or target.stat().st_size == 0:
        raise OSError(f"{label} save could not be verified")
    if status == "versioned":
        print(f"Original {label} path already existed; wrote versioned file: {target}")
    return target


def ensure_artifact_folder_if_requested(folder: str, label: str) -> bool:
    """Create a configured artifact folder only after explicit user approval."""
    folder_path = absolute_artifact_folder(folder)
    if folder_path.exists():
        return True
    try:
        if ask_yes_no(f"{label} folder does not exist: {folder_path}. Create it?", "n"):
            folder_path.mkdir(parents=True, exist_ok=True)
            print(f"Created {label} folder: {folder_path}")
            return True
    except (EOFError, UserQuit):
        pass
    print(f"{label} folder not created; related file save was skipped.")
    return False


def output_image_paths(
    settings: OrderedDict[str, str], run: HistoryEntry, panel_number: int | None = None
) -> tuple[str, str]:
    """Return repo-relative and absolute image paths for workflow text."""
    return artifact_paths(
        settings["output_folder"],
        next_available_asset_filename(settings, run, panel_number),
    )


def next_available_asset_filename(
    settings: OrderedDict[str, str], run: HistoryEntry, panel_number: int | None = None
) -> str:
    """Return a free canonical or minimum-two-digit ``-vNN`` family name, raising after version 999."""
    canonical = asset_filename(run, panel_number)
    stem = Path(canonical).stem
    folder = absolute_artifact_folder(settings["output_folder"])
    existing_versions: set[int] = set()

    try:
        if not (folder / canonical).exists():
            return canonical
    except OSError:
        pass

    for path in image_family_paths(
        settings, run, panel_number=panel_number, include_legacy=False
    ):
        version = asset_family_version(path.name, stem)
        if version is None:
            continue
        try:
            if path.exists():
                existing_versions.add(version)
        except OSError:
            continue

    if not existing_versions:
        return canonical

    for version in range(2, 1000):
        if version in existing_versions:
            continue
        candidate = f"{stem}-v{version:02d}.png"
        try:
            if not (folder / candidate).exists():
                return candidate
        except OSError:
            return candidate

    raise RuntimeError(f"could not find a non-overwriting image filename for {canonical}")


def script_prompt_archive_paths(
    settings: OrderedDict[str, str], run: HistoryEntry
) -> tuple[str, str]:
    """Return the repo-relative and absolute paths for the script prompt archive."""
    return artifact_paths(
        settings["prompts_given_folder"],
        prompt_artifact_filename(run, "script"),
    )


def build_workflow_instructions(
    settings: OrderedDict[str, str],
    run: HistoryEntry,
    panel_number: int | None = None,
    label: str = "",
    pillow_status: PillowStatus | None = None,
) -> str:
    """Build instructions for the AI coding agent that receives the prompt.

    Every write target is rendered as a resolved absolute local path so the
    receiving agent can save/copy artifacts without guessing where the repo is.
    Prompt archives and result logs follow the <timestamp>-<script filename>.md
    naming convention.
    """
    _panel_save_path, panel_absolute_path = output_image_paths(settings, run, panel_number)
    _prompt_archive_path, prompt_archive_absolute_path = artifact_paths(
        settings["prompts_given_folder"],
        prompt_artifact_filename(run, "LLM", label=label),
    )
    _results_log_path, results_log_absolute_path = artifact_paths(
        settings["results_log_folder"],
        prompt_artifact_filename(run, "LLM", label=label, results=True),
    )
    return WORKFLOW_TEMPLATE.format(
        panel_absolute_path=panel_absolute_path,
        prompt_archive_absolute_path=prompt_archive_absolute_path,
        results_log_absolute_path=results_log_absolute_path,
        pillow_workflow_line=pillow_workflow_line(pillow_status),
    )


def join_repo_relative_path(folder: str, filename: str) -> str:
    """Join a configured folder and filename as a repo-relative path string."""
    base = to_repo_relative_path(folder)
    parts = [part for part in base.replace("\\", "/").split("/") if part and part != "."]
    if not parts:
        parts = ["."]
    return "/".join(parts + [filename])


def to_repo_relative_path(value: str) -> str:
    """Return a repo-relative path when possible, preserving cross-drive absolute paths."""
    raw = value.strip()
    if not raw:
        return "."

    path = Path(raw)
    if path.is_absolute():
        try:
            relative = path.resolve().relative_to(TOOL_ROOT)
        except ValueError:
            try:
                relative = Path(os.path.relpath(path, TOOL_ROOT))
            except ValueError:
                return path.as_posix()
    else:
        relative = path

    return relative.as_posix()

__all__ = tuple(name for name in globals() if not name.startswith("__"))
