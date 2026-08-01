"""Read and assemble the bounded POSIX installer source bundle for tests."""

from __future__ import annotations

import re
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
SETUP_ROOT = REPO_ROOT / "setup"
ENTRY_POINT = SETUP_ROOT / "install-agent-kaizen.sh"
PARTS_ROOT = SETUP_ROOT / "install-agent-kaizen-posix"
PARTS_BEGIN = "# __AK_FUNCTION_MODULES_BEGIN__"
PARTS_END = "# __AK_FUNCTION_MODULES_END__"


def entry_point_text() -> str:
    return ENTRY_POINT.read_text(encoding="utf-8")


def part_paths(entry_point: str | None = None) -> tuple[Path, ...]:
    source = entry_point if entry_point is not None else entry_point_text()
    begin = source.index(PARTS_BEGIN)
    end = source.index(PARTS_END, begin)
    names = re.findall(r"install-agent-kaizen-posix/([a-z0-9_-]+\.sh)", source[begin:end])
    paths = tuple(PARTS_ROOT / name for name in dict.fromkeys(names))
    if not paths or any(not path.is_file() for path in paths):
        raise AssertionError("POSIX installer function modules are incomplete")
    return paths


def assembled_source() -> str:
    source = entry_point_text()
    begin = source.index(PARTS_BEGIN)
    end = source.index(PARTS_END, begin) + len(PARTS_END)
    functions = "\n\n".join(path.read_text(encoding="utf-8") for path in part_paths(source))
    return f"{source[:begin]}{functions}{source[end:]}"
