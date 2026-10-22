"""Complete recognized built-in runner commands without shell wrappers or settings writes."""

from __future__ import annotations

from pathlib import Path
from typing import Sequence

from .controller_bounds import PYTHON


def complete_builtin_command(
    command: Sequence[str], *, root: Path, controller_id: str,
) -> list[str]:
    """Supply invocation and storage arguments after exact built-in provider recognition.

    A runner started without them gets this interpreter, the campaign root, and a scratch folder named by the
    controller that runs it, so two controllers on one campaign never share a scratch folder.
    """

    result = list(command)
    if Path(result[0]).resolve() != PYTHON:
        result = [str(PYTHON), "-B", *result]
    defaults = {
        "--campaign-root": root,
        "--scratch": root / "process" / "scratch" / controller_id,
    }
    for option, value in defaults.items():
        if not any(item == option or item.startswith(option + "=") for item in result):
            result.extend((option, str(value)))
    return result
