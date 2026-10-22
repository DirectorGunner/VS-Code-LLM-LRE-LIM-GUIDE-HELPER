"""Citation evidence: hashing, minting, and verifying a citation against a tree.

A citation names a place; this module says whether the place still holds what was cited.
``hash_citation`` hashes the cited span, a window around it, and the whole file.
``mint_citation`` writes the citation for a location as it stands, with the head commit as the
edition when the root is a repository and a pincite abbreviating the exact hash.
``verify_citation`` resolves a citation against the tree and reports one of four statuses:
anchored, relocated, relocated_by_rename, or orphaned. Nothing here writes a record; every
result is computed and returned to the caller.
"""

from __future__ import annotations

import hashlib
import os
import subprocess
from dataclasses import replace
from pathlib import Path
from typing import Any, Callable, NoReturn

from kaizen_components.language_text import word
from .citation_grammar import Citation, format_citation
from .denials import KaizenDenied
from .paths import shown_path

RESOLUTION_STATUSES = ("anchored", "relocated", "relocated_by_rename", "orphaned")
WINDOW_MARGIN = 3
PINCITE_ABBREVIATION = 12
_MAX_SCAN_BYTES = 2 * 1024 * 1024


def _deny(code: str, **fields: Any) -> NoReturn:
    raise KaizenDenied(code, fields, exit_code=2)


def _lines_of(path: Path) -> list[str] | None:
    try:
        if not path.is_file() or path.stat().st_size > _MAX_SCAN_BYTES:
            return None
        return path.read_bytes().decode("utf-8", errors="replace").splitlines()
    except OSError:
        return None


def _hash_lines(lines: list[str]) -> str:
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()


def hash_citation(root: Path, citation: Citation) -> dict[str, str]:
    """The exact, window, and file hashes of a citation against the tree under ``root``."""

    lines = _lines_of(root / citation.path)
    if lines is None:
        _deny("DENIED_CITATION_SOURCE_UNREADABLE", path=citation.path)
    cited = citation.line_span
    if cited is None:
        file_hash = _hash_lines(lines)
        return {"exact_hash": file_hash, "window_hash": file_hash, "file_hash": file_hash}
    start, end = cited
    if end > len(lines):
        _deny("DENIED_CITATION_INVALID", citation=citation.cited_text,
              reason=word('runtime.core.answer.cited_lines_exceed_file', start=start, end=end, length=len(lines)))
    exact = _hash_lines(lines[start - 1:end])
    window = _hash_lines(lines[max(0, start - 1 - WINDOW_MARGIN):end + WINDOW_MARGIN])
    return {"exact_hash": exact, "window_hash": window, "file_hash": _hash_lines(lines)}


def head_commit(root: Path) -> str | None:
    """The head commit when ``root`` is the top level of a repository, else None.

    A tree that merely sits inside some larger repository is not versioned as itself, so its
    citations carry no edition.
    """

    try:
        proc = subprocess.run(
            ["git", "rev-parse", "--show-toplevel", "HEAD"],
            cwd=str(root), capture_output=True, text=True, encoding="utf-8", timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    lines = proc.stdout.split() if proc.returncode == 0 else []
    if len(lines) != 2:
        return None
    toplevel, head = lines
    if os.path.normcase(str(Path(toplevel).resolve())) != os.path.normcase(str(Path(root).resolve())):
        return None
    return head


def _relative_path(root: Path, path: str | Path) -> str:
    candidate = Path(str(path).replace("\\", "/"))
    if candidate.is_absolute():
        try:
            candidate = candidate.resolve().relative_to(root.resolve())
        except ValueError:
            _deny("DENIED_CITATION_INVALID", citation=shown_path(Path(path)),
                  reason=word('runtime.core.answer.path_lies_outside_root'))
    relative = candidate.as_posix()
    if relative.startswith("../") or relative == "..":
        _deny("DENIED_CITATION_INVALID", citation=relative, reason=word('runtime.core.answer.path_lies_outside_root'))
    return relative


def mint_citation(root: Path, path: str | Path, line_start: int | None = None,
                  line_end: int | None = None, abbreviation: int = PINCITE_ABBREVIATION) -> str:
    """The citation text for a location as it stands now.

    The edition is the head commit when ``root`` is a repository; the pincite abbreviates the
    exact hash to ``abbreviation`` hex characters, which the grammar bounds to 6 through 64.
    """

    if not 6 <= abbreviation <= 64:
        raise ValueError(f"abbreviation must be 6 through 64 hex characters, got {abbreviation}")
    if line_start is None and line_end is not None:
        _deny("DENIED_CITATION_INVALID", citation=shown_path(Path(path)), reason=word('runtime.core.answer.line_range_invalid'))
    if line_start is not None:
        line_end = line_start if line_end is None else line_end
        if line_start < 1 or line_end < line_start:
            _deny("DENIED_CITATION_INVALID", citation=f"{shown_path(Path(path))}:{line_start}-{line_end}",
                  reason=word('runtime.core.answer.line_range_invalid'))
    citation = Citation(
        cited_text="", path=_relative_path(root, path), line_start=line_start,
        line_end=line_end, edition=head_commit(root), pincite=None,
    )
    exact_hash = hash_citation(root, citation)["exact_hash"]
    return format_citation(replace(citation, pincite=exact_hash[:abbreviation]))


def _find_span(lines: list[str], span: int, matches: Callable[[str], bool]) -> tuple[int, int] | None:
    for start in range(0, len(lines) - span + 1):
        if matches(_hash_lines(lines[start:start + span])):
            return start + 1, start + span
    return None


def _search_file(path: Path, span: int, matches: Callable[[str], bool], method: str,
                 window_hash: str | None) -> tuple[str, int, int] | None:
    """Locate the cited content in one file by its span hash, then by the window hash."""

    lines = _lines_of(path)
    if lines is None:
        return None
    found = _find_span(lines, span, matches)
    if found is not None:
        return (method, *found)
    if window_hash is None:
        return None
    window_span = span + 2 * WINDOW_MARGIN
    found = _find_span(lines, min(window_span, len(lines)), window_hash.__eq__)
    if found is not None:
        start = found[0] + WINDOW_MARGIN
        return ("window-hash", start, min(start + span - 1, len(lines)))
    return None


def _rename_target(root: Path, commit: str, path: str) -> str | None:
    """The path's current name under the commit's rename history, or None."""

    try:
        proc = subprocess.run(
            ["git", "diff", "--name-status", "-M", commit, "HEAD"],
            cwd=str(root), capture_output=True, text=True, encoding="utf-8", timeout=60,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode != 0:
        return None
    for line in proc.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) == 3 and parts[0].startswith("R") and parts[1] == path:
            return parts[2]
    return None


def _result(status: str, method: str, path: str | None, start: int | None, end: int | None,
            pincite_match: bool | None) -> dict[str, Any]:
    return {
        "status": status, "method": method, "resolved_path": path,
        "resolved_line_start": start, "resolved_line_end": end, "pincite_match": pincite_match,
    }


def _span_hash(lines: list[str], citation: Citation, start: int | None, end: int | None) -> str:
    if citation.whole_file or start is None or end is None:
        return _hash_lines(lines)
    return _hash_lines(lines[start - 1:end])


def verify_citation(root: Path, citation: Citation,
                    hashes: dict[str, str] | None = None) -> dict[str, Any]:
    """Resolve a citation against the tree under ``root``; nothing is written.

    The reference is the exact hash in ``hashes`` when the caller kept the minting hashes,
    else the pincite, else nothing, in which case the location itself is the evidence. The
    order is the cited location, the same file by span hash then window hash, then the
    edition's rename-history target. ``pincite_match`` is None without a pincite.
    """

    exact = hashes.get("exact_hash") if hashes else None
    window = hashes.get("window_hash") if hashes else None
    pincite = citation.pincite
    if exact is not None:
        matches, method = exact.__eq__, "exact-hash"
    elif pincite is not None:
        matches, method = (lambda digest: digest.startswith(pincite)), "pincite"
    else:
        matches, method = (lambda digest: True), "exact-location"
    cited = citation.line_span
    span = 1 if cited is None else cited[1] - cited[0] + 1

    def resolved(status: str, how: str, path: str, lines: list[str],
                 start: int | None, end: int | None) -> dict[str, Any]:
        match = None
        if pincite is not None:
            match = _span_hash(lines, citation, start, end).startswith(pincite)
        return _result(status, how, path, start, end, match)

    cited_file = root / citation.path
    lines = _lines_of(cited_file)
    if lines is not None:
        in_range = cited is None or cited[1] <= len(lines)
        if in_range and matches(_span_hash(lines, citation, citation.line_start,
                                           citation.line_end)):
            return resolved("anchored", "exact-location", citation.path, lines,
                            citation.line_start, citation.line_end)
        if exact is not None or pincite is not None:
            found = _search_file(cited_file, span, matches, method, window)
            if found is not None:
                how, start, end = found
                return resolved("relocated", how, citation.path, lines, start, end)
    if citation.is_commit and citation.edition is not None:
        renamed = _rename_target(root, citation.edition, citation.path)
        target_lines = _lines_of(root / renamed) if renamed else None
        if renamed and target_lines is not None:
            if cited is None:
                if matches(_hash_lines(target_lines)):
                    return resolved("relocated_by_rename", "rename-history", renamed,
                                    target_lines, None, None)
            elif exact is None and pincite is None:
                if cited[1] <= len(target_lines):
                    return resolved("relocated_by_rename", "rename-history", renamed,
                                    target_lines, cited[0], cited[1])
            else:
                found = _search_file(root / renamed, span, matches, method, window)
                if found is not None:
                    _how, start, end = found
                    return resolved("relocated_by_rename", "rename-history", renamed,
                                    target_lines, start, end)
    return _result("orphaned", "none", None, None, None, False if pincite else None)


__all__ = [
    "PINCITE_ABBREVIATION",
    "RESOLUTION_STATUSES",
    "WINDOW_MARGIN",
    "hash_citation",
    "head_commit",
    "mint_citation",
    "verify_citation",
]
