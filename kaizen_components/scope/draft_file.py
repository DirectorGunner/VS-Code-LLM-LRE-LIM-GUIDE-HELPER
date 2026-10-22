"""The draft of a plan's tasks, or of tasks to insert into a plan: DRAFT.jsonl in a work folder, one task per line.

Anything may write the file: the scope plan draft_ verbs, a hand edit or a script. Each nonblank line is one JSON object of a
task's fields with its key, which the tool assigns when a line has none, and after: the key of another line, a task id
of the plan, or first. A line without after follows the line before it, and the first line of the file goes to the end
of the plan when it has no after. A line that does not parse is kept as written with its error, so the rest still
reads and a verb that rewrites the file never loses it.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from kaizen_components.denials import KaizenDenied
from kaizen_components.language_text import word
from kaizen_components.paths import DATA_ROOT
from kaizen_components.plan_request_files import initialize_command
from kaizen_components.planning_support import strict_json_object

DRAFT = "DRAFT.jsonl"
REVIEW = "DRAFT_REVIEW.md"
FIRST = "first"
TASK_FIELDS = ("title", "summary", "body", "action", "target", "destination")
LINE_FIELDS = ("key", *TASK_FIELDS, "after")
KEY = re.compile(r"d[1-9][0-9]{0,5}")
_BOM = b"\xef\xbb\xbf"
# The end of the plan, where the first line of a file without after goes.
_END = ("end", None)


@dataclass(frozen=True)
class Draft:
    """One draft's folder, the work_path stored for it, its allocation, and the plan that holds the folder, if any."""

    folder: Path
    work_path: str
    allocation_id: str | None
    plan_id: str | None

    @property
    def path(self) -> Path:
        return self.folder / DRAFT

    @property
    def shown(self) -> str:
        return f"{self.work_path}/{DRAFT}"


@dataclass
class Line:
    """One nonblank line: its number in the file, its text as written, and its object or the reason it has none."""

    number: int
    raw: str
    fields: dict[str, Any] | None
    error: dict[str, Any] | None = None

    @property
    def parsed(self) -> dict[str, Any]:
        """The object of a line its reader already found parsed, as a check, promote or verb reaches it."""
        assert self.fields is not None
        return self.fields

    @property
    def key(self) -> str | None:
        value = (self.fields or {}).get("key")
        return value if isinstance(value, str) else None


def locate(conn: Any, record_id: str) -> Draft:
    """The draft an allocation id or a plan id names: a new plan's draft in an unbound allocation, or the draft of the
    plan that holds the folder."""

    work_path = allocation_id = plan_id = None
    if record_id.startswith("wa_"):
        row = conn.execute("SELECT work_path FROM work_allocation WHERE id=?", (record_id,)).fetchone()
        if row is not None:
            work_path, allocation_id = row[0], record_id
            plan = conn.execute("SELECT id FROM plans WHERE work_path=? ORDER BY id LIMIT 1", (work_path,)).fetchone()
            plan_id = plan[0] if plan is not None else None
    elif record_id.startswith("p_"):
        row = conn.execute("SELECT work_path FROM plans WHERE id=?", (record_id,)).fetchone()
        if row is not None and row[0]:
            work_path, plan_id = row[0], record_id
            allocation = conn.execute("SELECT id FROM work_allocation WHERE work_path=?", (work_path,)).fetchone()
            allocation_id = allocation[0] if allocation is not None else None
    if work_path is None:
        raise KaizenDenied(
            "DENIED_DRAFT_UNKNOWN",
            {"id": record_id, "required_action": word('runtime.scope.draft.unknown', id=record_id,
                                                         command_initialize=initialize_command())},
            exit_code=2,
        )
    return Draft(DATA_ROOT.joinpath(*work_path.split("/")), work_path, allocation_id, plan_id)


def _parsed(number: int, data: bytes) -> Line:
    """One line read strictly: valid UTF-8 holding one JSON object, its line ending and byte order mark aside."""

    body = data.rstrip(b"\r")
    if number == 1 and body.startswith(_BOM):
        body = body[len(_BOM):]
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError:
        return Line(number, data.decode("utf-8", "replace"), None, {"code": "DENIED_DRAFT_LINE_ENCODING"})
    try:
        return Line(number, text, strict_json_object(text))
    except KaizenDenied as denied:
        return Line(number, text, None, {"code": denied.code, "reason": denied.fields.get("reason")})


def read_lines(path: Path) -> tuple[list[Line], bytes]:
    """Every nonblank line of the draft, and the file's bytes; a draft not yet written has none."""

    try:
        data = path.read_bytes()
    except FileNotFoundError:
        return [], b""
    lines = [_parsed(number, chunk) for number, chunk in enumerate(data.split(b"\n"), start=1)
             if chunk.strip(b"\r\t ").removeprefix(_BOM)]
    return lines, data


def new_key(lines: list[Line]) -> str:
    """The next key above every key in use."""

    used = [int(line.key[1:]) for line in lines if line.key is not None and KEY.fullmatch(line.key)]
    return f"d{max(used, default=0) + 1}"


def render(line: Line) -> str:
    """A line as the file holds it: a parsed line in field order, a broken one exactly as written."""

    if line.fields is None:
        return line.raw
    ordered = {name: line.fields[name] for name in LINE_FIELDS if name in line.fields}
    ordered.update({name: value for name, value in line.fields.items() if name not in ordered})
    return json.dumps(ordered, ensure_ascii=False)


def write_lines(path: Path, lines: list[Line]) -> None:
    """Write the draft through a temporary file beside it, one line each with a line feed, so a reader never sees half
    a file."""

    text = "".join(render(line) + "\n" for line in lines)
    temporary = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    temporary.write_bytes(text.encode("utf-8"))
    os.replace(temporary, path)


def placed(lines: list[Line], members: list[str]) -> tuple[list[tuple[str, Any]], dict[int, str]]:
    """The plan's tasks in order with every parsed draft line placed after its anchor, as promote will place them, and
    the lines whose anchor names nothing, or that a loop or such a line keeps unplaced, by line number.

    Lines anchored to one place keep their file order there: each node's lines follow it in file order, each with its
    own lines after it.
    """

    parsed = [line for line in lines if line.fields is not None]
    keys = {line.key: line for line in parsed if line.key is not None}
    task_ids = set(members)
    children: dict[tuple[str, Any], list[Line]] = {}
    unplaced: dict[int, str] = {}
    previous: Line | None = None
    for line in parsed:
        after = line.parsed.get("after")
        if after is None:
            node = ("line", previous.number) if previous is not None else _END
        elif after == FIRST:
            node = ("first", None)
        elif after in keys and keys[after] is not line:
            node = ("line", keys[after].number)
        elif after in task_ids:
            node = ("task", after)
        else:
            unplaced[line.number] = "anchor_unknown"
            previous = line
            continue
        children.setdefault(node, []).append(line)
        previous = line
    sequence: list[tuple[str, Any]] = []
    seen: set[int] = set()

    def emit(node: tuple[str, Any]) -> None:
        for child in children.get(node, ()):
            if child.number in seen:
                continue
            seen.add(child.number)
            sequence.append(("line", child))
            emit(("line", child.number))

    emit(("first", None))
    for task_id in members:
        sequence.append(("task", task_id))
        emit(("task", task_id))
    emit(_END)
    for line in parsed:
        if line.number not in seen and line.number not in unplaced:
            unplaced[line.number] = "anchor_unplaced"
    return sequence, unplaced


__all__ = ["DRAFT", "FIRST", "KEY", "LINE_FIELDS", "REVIEW", "TASK_FIELDS", "Draft", "Line", "locate", "new_key",
           "placed", "read_lines", "render", "write_lines"]
