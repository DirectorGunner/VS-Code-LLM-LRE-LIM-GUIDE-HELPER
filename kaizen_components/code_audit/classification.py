"""Repository-role classification for Q11 and Q12 inventory reads."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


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
EXCLUDED_ROOTS = frozenset({"ai", "user"})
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
        super().__init__(f"{path}: {classification.reason}")
        self.path = path
        self.classification = classification


def _is_link(path: Path) -> bool:
    return path.is_symlink() or bool(getattr(path, "is_junction", lambda: False)())


def classify_file(path: Path, workspace: Path) -> CodeClassification:
    """Classify a file by repository role instead of extension alone."""

    if _is_link(path):
        return CodeClassification(False, "link", "links and junctions are excluded")
    try:
        relative = path.relative_to(workspace)
    except ValueError:
        return CodeClassification(False, "outside-workspace", "path is outside the selected workspace")
    parts = tuple(part.casefold() for part in relative.parts)
    if parts and parts[0] in EXCLUDED_ROOTS:
        return CodeClassification(False, "private-or-runtime", f"{relative.parts[0]}/ is always excluded")
    excluded = next((part for part in parts[:-1] if part in EXCLUDED_DIRECTORIES), None)
    if excluded:
        return CodeClassification(False, "dependency-build-cache-vcs", f"{excluded}/ is always excluded")

    name = path.name.casefold()
    suffix = path.suffix.casefold()
    if name in GENERATED_NAMES or suffix in GENERATED_SUFFIXES:
        return CodeClassification(False, "generated-artifact", "generated lock/data artifacts are excluded")
    if suffix in {".md", ".markdown", ".rst", ".txt"}:
        return CodeClassification(False, "governance-or-documentation", "governance and documentation files are excluded")
    documentation_html = (
        parts[:1] == ("docs",)
        or path.stem.casefold() in {"architecture", "design", "docs", "documentation", "readme"}
    )
    if suffix in {".html", ".htm"} and documentation_html:
        return CodeClassification(False, "documentation-html", "documentation HTML is excluded")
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
            return CodeClassification(False, "unreadable", f"file could not be inspected: {error}")
    return CodeClassification(False, "unsupported-role", "file role is not an authored code role")


__all__ = [
    "CONFIG_SUFFIXES",
    "CodeClassification",
    "EXCLUDED_DIRECTORIES",
    "EXCLUDED_ROOTS",
    "NonCodeTargetError",
    "SOURCE_NAMES",
    "SOURCE_SUFFIXES",
    "STYLE_SUFFIXES",
    "classify_file",
]
