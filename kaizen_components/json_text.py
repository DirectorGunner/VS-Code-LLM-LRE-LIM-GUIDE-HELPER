"""The one JSON writer: every character written as itself.

Python's json module writes every non-ASCII character as a backslash, u and four hex digits unless a call passes
ensure_ascii=False, so a name, a sentence or a path with an accent reaches a file, a stored column or an answer as
a code. Every text site of the tool writes through this module instead: json_text gives the document with its
characters, write_json puts it in a file as UTF-8 with LF line ends and a final newline, and print_json sends it
to a stream, escaping only when the stream's encoding cannot carry a character, so the output stays valid JSON on
a console that is not UTF-8. A hash input keeps its own canonical form and does not come here, because changing
its bytes would change every stored content hash.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any


def json_text(value: Any, *, indent: int | None = None, sort_keys: bool = False, **options: Any) -> str:
    """The JSON document of the value with every character written as itself.

    Any other json.dumps option, such as separators for a compact document or default for a value the module
    cannot serialize on its own, passes through; ensure_ascii is never one of them.
    """

    return json.dumps(value, indent=indent, sort_keys=sort_keys, ensure_ascii=False, **options)


def write_json(path: Path, value: Any, *, indent: int | None = 2, sort_keys: bool = False) -> None:
    """Write the document to the file as UTF-8 with LF line ends and a final newline, replacing what was there."""

    Path(path).write_bytes((json_text(value, indent=indent, sort_keys=sort_keys) + "\n").encode("utf-8"))


def print_json(value: Any, *, file: Any = None, indent: int | None = 2, sort_keys: bool = False) -> None:
    """Print the document to the stream with its characters, or with codes when the stream cannot carry them."""

    stream = sys.stdout if file is None else file
    text = json_text(value, indent=indent, sort_keys=sort_keys)
    encoding = getattr(stream, "encoding", None) or "utf-8"
    try:
        text.encode(encoding)
    except (UnicodeEncodeError, LookupError):
        text = json.dumps(value, indent=indent, sort_keys=sort_keys, ensure_ascii=True)
    print(text, file=stream)


__all__ = ["json_text", "print_json", "write_json"]
