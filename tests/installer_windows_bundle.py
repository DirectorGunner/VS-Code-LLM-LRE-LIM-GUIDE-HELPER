"""Read and assemble the bounded Windows installer source bundle for tests."""

from __future__ import annotations

import re
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
SETUP_ROOT = REPO_ROOT / "setup"
LAUNCHER = SETUP_ROOT / "Install-Agent-Kaizen.cmd"
ENTRY_POINT = SETUP_ROOT / "install-agent-kaizen.ps1"
PARTS_ROOT = SETUP_ROOT / "install-agent-kaizen-windows"
PARTS_BEGIN = "# __AK_FUNCTION_MODULES_BEGIN__"
PARTS_END = "# __AK_FUNCTION_MODULES_END__"


def launcher_text() -> str:
    return LAUNCHER.read_text(encoding="utf-8")


def entry_point_text() -> str:
    return ENTRY_POINT.read_text(encoding="utf-8")


def part_paths(entry_point: str | None = None) -> tuple[Path, ...]:
    source = entry_point if entry_point is not None else entry_point_text()
    begin = source.index(PARTS_BEGIN)
    end = source.index(PARTS_END, begin)
    names = re.findall(r"'([a-z0-9_-]+\.ps1)'", source[begin:end])
    if not names:
        raise AssertionError("Windows installer function modules are not declared")
    paths = tuple(PARTS_ROOT / name for name in names)
    missing = [str(path) for path in paths if not path.is_file()]
    if missing:
        raise AssertionError(f"Windows installer function modules are missing: {missing}")
    return paths


def assembled_payload() -> str:
    source = entry_point_text()
    begin = source.index(PARTS_BEGIN)
    end = source.index(PARTS_END, begin) + len(PARTS_END)
    functions = "\n\n".join(path.read_text(encoding="utf-8") for path in part_paths(source))
    return f"{source[:begin]}{functions}{source[end:]}"


def combined_source_text() -> str:
    return f"{launcher_text()}\n{assembled_payload()}"
