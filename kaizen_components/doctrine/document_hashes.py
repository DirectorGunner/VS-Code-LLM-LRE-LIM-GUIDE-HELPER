"""Hash every authored document under ``docs/`` so an unrequested edit is one changed column.

The manifest is a flat table of path, byte count, and SHA-256 over the bytes exactly as they sit on
disk, with no normalization, because a line-ending change or a stripped trailing newline is itself
an alteration worth seeing.

Four things stay out. The manifest omits itself, since a file holding its own digest would
invalidate that digest the moment it was written. It omits compiled bytecode, which is rewritten on
import. It omits ``docs/generated/``, whose files are rewritten by the run that produces them, so a
regenerated artifact would otherwise report drift that no one caused. It omits ``docs/CLI/``, the
command reference that ``manage cli commands --regenerate`` writes and ``--check`` guards itself.

This is a wider net than ``discovery.discover_documents``, which finds the authority documents that
drive doctrine sync and reads only top-level HTML. Every authored document under ``docs/`` is
covered here, authority or not, at any depth.
"""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

from ..paths import TOOL_ROOT, shown_path

DOCUMENT_SUFFIXES = frozenset({".md", ".html"})
SKIP_DIRECTORIES = frozenset({"__pycache__", "generated", "CLI"})
MANIFEST_RELATIVE = "docs/generated/SHA_256.md"

_HEADER = """# Document hashes

Every authored document under `docs/` with the SHA-256 of its bytes exactly as they sit on disk. Compare a
file against its row to see whether it was altered.

This manifest omits itself, because a file holding its own digest would invalidate that digest the
moment it was written. It also omits compiled bytecode, which is rewritten on import, and
`docs/generated/`, whose files are rewritten by the run that produces them.

| Document | Bytes | SHA-256 |
| --- | --- | --- |
"""


def authored_documents(docs_root: Path) -> tuple[tuple[Path, ...], int]:
    """Covered documents in a platform-stable order, and how many files were left uncovered.

    Sorting ``Path`` objects compares them case-insensitively on Windows and case-sensitively
    elsewhere, so one tree would render two different manifests. Sorting the posix text fixes the
    order on every platform.
    """

    covered: list[Path] = []
    uncovered = 0
    for path in sorted(docs_root.rglob("*"), key=lambda item: item.as_posix()):
        if not path.is_file():
            continue
        if SKIP_DIRECTORIES & set(path.relative_to(docs_root).parts):
            uncovered += 1
        elif path.suffix.lower() in DOCUMENT_SUFFIXES:
            covered.append(path)
        else:
            uncovered += 1
    return tuple(covered), uncovered


def render_manifest(repo_root: Path, documents: tuple[Path, ...]) -> str:
    """The manifest text for one document set, read as bytes and hashed without normalization."""

    rows = []
    for path in documents:
        raw = path.read_bytes()
        relative = path.relative_to(repo_root).as_posix()
        rows.append(f"| `{relative}` | {len(raw)} | `{hashlib.sha256(raw).hexdigest()}` |")
    return _HEADER + "\n".join(rows) + "\n"


def write_manifest(repo_root: Path | None = None) -> tuple[Path, int, int]:
    """Write the manifest and return its path, the covered count, and the uncovered count."""

    root = TOOL_ROOT if repo_root is None else repo_root
    docs_root = root / "docs"
    documents, uncovered = authored_documents(docs_root)
    if not documents:
        raise ValueError(f"no documents found under {shown_path(docs_root)}")

    manifest = root / MANIFEST_RELATIVE
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text(render_manifest(root, documents), encoding="utf-8", newline="\n")
    return manifest, len(documents), uncovered


def main() -> int:
    _manifest, covered, uncovered = write_manifest()
    print(f"{MANIFEST_RELATIVE}: {covered} documents hashed, {uncovered} other files not covered")
    return 0


if __name__ == "__main__":
    sys.exit(main())
