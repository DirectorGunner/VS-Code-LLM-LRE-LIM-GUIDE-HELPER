"""Repository-role classification for code audit and code-vector inventory reads."""

from __future__ import annotations

from kaizen_components import message_display as display

from dataclasses import dataclass
from pathlib import Path

from kaizen_components.paths import DATA_FOLDERS, shown_path


SOURCE_SUFFIXES = frozenset({
    ".asm", ".bat", ".c", ".cjs", ".cmd", ".cpp", ".cs", ".dart", ".ex", ".exs",
    ".fs", ".fsx", ".go", ".groovy", ".h", ".hpp", ".java", ".js", ".jsx", ".kt",
    ".kts", ".lua", ".m", ".mjs", ".mm", ".php", ".pl", ".pm", ".proto", ".ps1",
    ".psd1", ".psm1", ".py", ".pyi", ".pyw", ".r", ".rb", ".rs", ".s", ".scala",
    ".sh", ".sol", ".sql", ".swift", ".tcl", ".ts", ".tsx", ".vb", ".vue", ".svelte",
    ".zig",
})
STYLE_SUFFIXES = frozenset({".css", ".less", ".scss"})
CONFIG_SUFFIXES = frozenset({".ini", ".json", ".toml", ".xml", ".yaml", ".yml"})
SOURCE_NAMES = frozenset({
    "cmakelists.txt", "dockerfile", "jenkinsfile", "justfile", "makefile", "sconstruct",
})
EXCLUDED_DIRECTORIES = frozenset({
    ".agents", ".cache", ".claude", ".codex", ".git", ".gradle", ".hg", ".mypy_cache",
    ".next", ".nox", ".pytest_cache", ".ruff_cache", ".svn", ".tox", ".venv",
    "__pycache__", "__pypackages__", "_workspace", "bin", "bower_components", "build",
    "coverage", "dist", "node_modules", "obj", "out", "pods", "target", "third_party",
    "vendor", "venv",
})
GENERATED_NAMES = frozenset({
    "cargo.lock", "composer.lock", "package-lock.json", "pnpm-lock.yaml", "poetry.lock",
    "uv.lock", "yarn.lock",
})
GENERATED_SUFFIXES = frozenset({
    ".db", ".db-shm", ".db-wal", ".lock", ".log", ".jsonl", ".sqlite", ".sqlite3",
})


@dataclass(frozen=True)
class CodeClassification:
    """One role-based classification with a stable reason."""

    is_code: bool
    role: str
    reason: str


class NonCodeTargetError(RuntimeError):
    """An explicitly requested file is not authored code."""

    def __init__(self, path: Path, classification: CodeClassification) -> None:
        super().__init__(f"{shown_path(path)}: {classification.reason}")
        self.path = path
        self.classification = classification


def _is_link(path: Path) -> bool:
    return path.is_symlink() or bool(getattr(path, "is_junction", lambda: False)())


def data_folder_keys(workspace: Path) -> tuple[str, ...]:
    """The workspace-relative keys of Kaizen's data folders that lie inside the audited workspace.

    A folder is left out by where it is rather than by its name, so Kaizen's own db and work folders
    stay out of Kaizen's audit while another project's own db or work source folder is audited.
    """

    keys: list[str] = []
    for folder in DATA_FOLDERS:
        try:
            relative = folder.relative_to(workspace)
        except ValueError:
            continue
        if relative.parts:
            keys.append(relative.as_posix())
    return tuple(keys)


def data_folder_of(relative: str, folders: tuple[str, ...]) -> str | None:
    """The data-folder key holding one workspace-relative POSIX path, or None when no listed folder holds it."""

    key = relative.casefold()
    return next(
        (folder for folder in folders if key == folder.casefold() or key.startswith(folder.casefold() + "/")),
        None,
    )


def self_ignored(directory: Path) -> bool:
    """Whether a folder's own .gitignore ignores everything in it, the mark tools leave on folders they generate."""

    try:
        text = (directory / ".gitignore").read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return False
    patterns = [line.strip() for line in text.splitlines() if line.strip() and not line.strip().startswith("#")]
    return patterns == ["*"]


def _classified(role: str, message: display.Message) -> CodeClassification:
    """Retain the canonical record while carrying explicit human reason ownership outside its fields."""
    result = CodeClassification(False, role, message.canonical)
    object.__setattr__(result, '_kaizen_reason_message', message)
    return result


def classify_file(path: Path, workspace: Path) -> CodeClassification:
    """Classify a file by repository role instead of extension alone."""

    if _is_link(path):
        return _classified("link", display.text('core.verify.code_classification.link'))
    try:
        relative = path.relative_to(workspace)
    except ValueError:
        return CodeClassification(False, "outside-workspace", "path is outside the selected workspace")
    folder = data_folder_of(relative.as_posix(), data_folder_keys(workspace))
    if folder:
        return _classified("private-or-runtime", display.text('core.verify.code_classification.data', folder=display.capture(folder)))
    parts = tuple(part.casefold() for part in relative.parts)
    excluded = next((part for part in parts[:-1] if part in EXCLUDED_DIRECTORIES), None)
    if excluded:
        return _classified("dependency-build-cache-vcs", display.text('core.verify.code_classification.dependency', folder=display.capture(excluded)))
    generated = next((parent for depth in range(1, len(relative.parts))
                      if self_ignored(parent := workspace.joinpath(*relative.parts[:depth]))), None)
    if generated is not None:
        return _classified("generated-artifact", display.text(
            'core.verify.code_classification.self_ignored', folder=display.capture(generated.relative_to(workspace).as_posix())))

    name = path.name.casefold()
    suffix = path.suffix.casefold()
    if name in GENERATED_NAMES or suffix in GENERATED_SUFFIXES:
        return _classified("generated-artifact", display.text('core.verify.code_classification.generated'))
    if suffix in {".md", ".markdown", ".rst", ".txt"}:
        return _classified("governance-or-documentation", display.text('core.verify.code_classification.documentation'))
    documentation_html = (
        parts[:1] == ("docs",)
        or path.stem.casefold() in {"architecture", "design", "docs", "documentation", "readme"}
    )
    if suffix in {".html", ".htm"} and documentation_html:
        return _classified("documentation-html", display.text('core.verify.code_classification.html'))
    if suffix in SOURCE_SUFFIXES or name in SOURCE_NAMES:
        return CodeClassification(True, "authored-source", "recognized authored source")
    if suffix in STYLE_SUFFIXES:
        return CodeClassification(True, "authored-style", "recognized authored style")
    if suffix in CONFIG_SUFFIXES:
        return CodeClassification(True, "authored-configuration", "recognized authored configuration or schema")
    if suffix in {".html", ".htm"}:
        return CodeClassification(True, "authored-markup", "non-documentation markup is authored code")
    if not suffix:
        try:
            with path.open("rb") as source:
                if source.read(2) == b"#!":
                    return CodeClassification(True, "authored-script", "executable shebang script")
        except OSError as error:
            return _classified("unreadable", display.text('core.verify.code_classification.unreadable', error=display.capture(error)))
    return _classified("unsupported-role", display.text('core.verify.code_classification.unsupported'))


__all__ = [
    "CONFIG_SUFFIXES",
    "CodeClassification",
    "EXCLUDED_DIRECTORIES",
    "NonCodeTargetError",
    "SOURCE_NAMES",
    "SOURCE_SUFFIXES",
    "STYLE_SUFFIXES",
    "classify_file",
    "data_folder_keys",
    "data_folder_of",
    "self_ignored",
]
