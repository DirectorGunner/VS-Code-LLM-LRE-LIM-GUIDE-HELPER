"""Fail when the retired secondary editor product remains in a live or shippable surface."""

from __future__ import annotations

import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
SCAN_ROOTS = (REPO_ROOT / "extension", REPO_ROOT / "kaizen_components", REPO_ROOT / "tests", REPO_ROOT / "setup")
SCAN_FILES = (REPO_ROOT / "README.md", REPO_ROOT / "AGENTS.md", REPO_ROOT / "CLAUDE.md")
TEXT_SUFFIXES = frozenset({".cjs", ".cmd", ".html", ".js", ".json", ".md", ".mjs", ".py", ".ps1", ".sh", ".ts"})
SKIP_PARTS = frozenset({".git", "node_modules", "__pycache__"})


def _forbidden_tokens() -> tuple[str, ...]:
    """Build retired identifiers without making this guard match itself."""
    return (
        "Test" + " Extension",
        "test" + "-extension",
        "test" + "_extension",
        "test" + "Extension",
        "DENIED_" + "TEST_EXTENSION_",
        "KAIZEN_" + "TEST_EXTENSION",
        "kaizen." + "testExtension.open",
    )


def _candidate_files() -> list[Path]:
    """Return deterministic live-source candidates while excluding dependencies and caches."""
    candidates = list(SCAN_FILES)
    for root in SCAN_ROOTS:
        candidates.extend(
            path for path in root.rglob("*")
            if path.is_file() and path.suffix.lower() in TEXT_SUFFIXES and not (set(path.parts) & SKIP_PARTS)
        )
    return sorted(set(candidates), key=lambda path: path.as_posix().casefold())


class RetiredProductAbsenceTest(unittest.TestCase):
    def test_live_and_shippable_surfaces_are_absent(self) -> None:
        """Reject retired identifiers in paths or text; immutable history is outside the scan roots."""
        findings: list[str] = []
        tokens = _forbidden_tokens()
        this_file = Path(__file__).resolve()
        for path in _candidate_files():
            relative = path.relative_to(REPO_ROOT).as_posix()
            if path.resolve() == this_file:
                continue
            lowered_path = relative.casefold()
            for token in tokens:
                if token.casefold() in lowered_path:
                    findings.append(f"path:{relative}:{token}")
            try:
                text = path.read_text(encoding="utf-8")
            except (OSError, UnicodeError):
                continue
            for token in tokens:
                if token in text:
                    findings.append(f"text:{relative}:{token}")
        self.assertEqual(findings, [], "retired product surface remains:\n" + "\n".join(findings))


if __name__ == "__main__":
    unittest.main()
