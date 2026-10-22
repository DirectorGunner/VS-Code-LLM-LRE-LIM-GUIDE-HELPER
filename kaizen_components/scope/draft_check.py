"""Judge a draft as a file: every problem at once, each with its line, key, rule and fix.

The check never asks how the draft was written. It calls the functions plan and task creation call, _task_definition on
each line's fields and walk_targets on the targets in promote order, so a draft that passes cannot be refused at
promote for anything they test. Its other rules catch what a hand edit or a script gets wrong: a line that is not one
JSON object, a field no task line has, a missing or repeated key, an anchor that names nothing, a carriage return or
byte order mark, an em or en dash, a path written absolute or with backslashes, a target naming more than one file,
and an English pack file whose Spanish partner is in neither the draft nor the plan.
"""
from __future__ import annotations

import difflib
import re
from pathlib import PureWindowsPath
from typing import Any

from kaizen_components.denials import KaizenDenied
from kaizen_components.language_text import command, word
from kaizen_components.paths import resolve_user_path
from kaizen_components.plan_task_support import _members, _plan_row, _task_definition, _task_row
from kaizen_components.scope.draft_file import KEY, LINE_FIELDS, TASK_FIELDS, Draft, Line, new_key, placed
from kaizen_components.scope.task_target_walk import walk_targets

_DASHES = ("\u2014", "\u2013")
_TEXT_FIELDS = ("title", "summary", "body")
_PATH_FIELDS = ("target", "destination")
_REQUIRED = ("action", "target")
_ENGLISH_PACK = re.compile(r"(?P<owner>.+)/languages/english/(?:english_(?P<topic>\w+)|__init__)\.py")


def _problem(number: int | None, key: str | None, rule: str, fix: str, **details: Any) -> dict[str, Any]:
    return {"line": number, "key": key, "rule": rule, **details, "fix": fix}


def _fix_command() -> str:
    return f"kaizen.py {command('scope', 'plan', 'draft_fix')}"


def plan_tasks(conn: Any, draft: Draft) -> list[dict[str, Any]]:
    """The tasks of the plan that holds the draft's folder, in order; a new plan's draft has none."""

    if draft.plan_id is None:
        return []
    plan = _plan_row(conn, draft.plan_id)
    return [_task_row(conn, member["task_id"]) for member in _members(conn, plan["current_revision_id"])]


def _bytes_problems(raw: bytes) -> list[dict[str, Any]]:
    problems = []
    if raw.startswith(b"\xef\xbb\xbf"):
        problems.append(_problem(1, None, "bom", word('runtime.scope.draft.fix.bom', command_fix=_fix_command())))
    for number, chunk in enumerate(raw.split(b"\n"), start=1):
        if b"\r" in chunk:
            problems.append(_problem(number, None, "line_ending",
                                     word('runtime.scope.draft.fix.line_ending', command_fix=_fix_command())))
    return problems


def _field_problems(line: Line, lines: list[Line]) -> list[dict[str, Any]]:
    """The problems of one parsed line's own fields, before its task definition is checked."""

    fields, problems = line.parsed, []
    for name in fields:
        if name in LINE_FIELDS:
            continue
        nearest = difflib.get_close_matches(name, LINE_FIELDS, n=1)
        fix = (word('runtime.scope.draft.fix.field_unknown', field=name, nearest=nearest[0]) if nearest
               else word('runtime.scope.draft.fix.field_unknown_none', field=name, fields=", ".join(LINE_FIELDS)))
        problems.append(_problem(line.number, line.key, "field_unknown", fix, field=name,
                                 nearest=nearest[0] if nearest else None))
    for name in LINE_FIELDS:
        if name in fields and not isinstance(fields[name], str):
            problems.append(_problem(line.number, line.key, "value_type",
                                     word('runtime.scope.draft.fix.value_type', field=name), field=name))
    key = fields.get("key")
    if key is None:
        problems.append(_problem(line.number, None, "key_missing",
                                 word('runtime.scope.draft.fix.key_missing', command_fix=_fix_command())))
    elif isinstance(key, str) and not KEY.fullmatch(key):
        problems.append(_problem(line.number, None, "key_form",
                                 word('runtime.scope.draft.fix.key_form', example=new_key(lines), command_fix=_fix_command()), found=key))
    missing = [name for name in _REQUIRED if name not in fields]
    if missing:
        problems.append(_problem(line.number, line.key, "required",
                                 word('runtime.scope.draft.fix.required', fields=", ".join(missing)),
                                 fields=missing))
    for name in _TEXT_FIELDS:
        if isinstance(fields.get(name), str) and any(dash in fields[name] for dash in _DASHES):
            problems.append(_problem(line.number, line.key, "dash", word('runtime.scope.draft.fix.dash', field=name),
                                     field=name))
    for name in _PATH_FIELDS:
        value = fields.get(name)
        if isinstance(value, str) and ("\\" in value or value.startswith("/") or PureWindowsPath(value).is_absolute()):
            problems.append(_problem(line.number, line.key, "path_form",
                                     word('runtime.scope.draft.fix.path_form', field=name), field=name))
    target = fields.get("target")
    if isinstance(target, str) and len([part for part in target.split(",") if part.strip()]) > 1:
        problems.append(_problem(line.number, line.key, "one_target",
                                 word('runtime.scope.draft.fix.one_target', target=target)))
    return problems


def _definition(line: Line, problems: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The line's task as creation defines it, or None after recording why creation would refuse it."""

    fields = line.parsed
    if any(not isinstance(fields.get(name), str) for name in TASK_FIELDS if name in fields):
        return None
    try:
        spec = _task_definition({name: fields[name] for name in TASK_FIELDS if name in fields},
                                where=f"line {line.number}")
    except KaizenDenied as denied:
        problems.append(_problem(line.number, line.key, "task", denied.fields.get("required_action", denied.code),
                                 code=denied.code))
        return None
    if spec["target"] is None:
        return None
    try:
        for name in _PATH_FIELDS:
            if spec[name] is not None:
                resolve_user_path(spec[name], require_file=False)
    except KaizenDenied as denied:
        problems.append(_problem(line.number, line.key, "path_root", denied.fields.get("required_action", denied.code),
                                 code=denied.code))
        return None
    return spec


def _target_problems(sequence: list[tuple[str, Any]], specs: dict[int, dict[str, Any]],
                     tasks: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """Walk the targets in promote order as creation walks them, and walk again without each refused task until the
    walk passes, so every target that cannot be right is named."""

    walked: list[dict[str, Any]] = []
    owners: dict[str, Line | None] = {}
    for kind, item in sequence:
        if kind == "task":
            row = tasks[item]
            if row["state"] == "ready" and row["action"] is not None:
                marker = f"task {row['task_number']}"
                walked.append({"task_number": marker, "title": row["title"],
                               **{name: row[name] for name in ("action", "target", "destination")}})
                owners[marker] = None
        elif item.number in specs:
            marker = f"line {item.number}"
            walked.append({**specs[item.number], "task_number": marker})
            owners[marker] = item
    problems = []
    while walked:
        try:
            walk_targets(walked)
            break
        except KaizenDenied as denied:
            marker = denied.fields.get("task_number")
            refused = next(spec for spec in walked if spec["task_number"] == marker)
            walked.remove(refused)
            line = owners[refused["task_number"]]
            if denied.code == "DENIED_TARGET_EXISTS":
                rule, fix = "target_exists", word('runtime.scope.draft.fix.target_exists', target=refused["target"])
            else:
                rule, fix = "target_missing", word('runtime.scope.draft.fix.target_missing', target=refused["target"])
            details = {"target": refused["target"]}
            if line is None:
                details["task"] = marker
            problems.append(_problem(line.number if line else None, line.key if line else None, rule, fix,
                                     **details))
    return problems


def _partner_problems(lines: list[Line], specs: dict[int, dict[str, Any]],
                      tasks: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    targets = {spec["target"] for spec in specs.values()}
    targets |= {row["target"] for row in tasks.values() if row["target"]}
    problems = []
    for line in lines:
        spec = specs.get(line.number)
        if spec is None:
            continue
        match = _ENGLISH_PACK.fullmatch(spec["target"])
        if match is None:
            continue
        name = f"spanish_{match['topic']}.py" if match["topic"] else "__init__.py"
        partner = f"{match['owner']}/languages/spanish/{name}"
        if partner not in targets:
            problems.append(_problem(line.number, line.key, "spanish_partner",
                                     word('runtime.scope.draft.fix.spanish_partner', partner=partner,
                                          target=spec["target"]), partner=partner))
    return problems


def check(conn: Any, draft: Draft, lines: list[Line], raw: bytes) -> list[dict[str, Any]]:
    """Every problem of the draft, in line order, each with its line, key, rule and fix."""

    problems = _bytes_problems(raw)
    by_key: dict[str, list[Line]] = {}
    specs: dict[int, dict[str, Any]] = {}
    for line in lines:
        if line.fields is None:
            error = line.error
            assert error is not None  # a line without an object records why it has none
            if error["code"] == "DENIED_DRAFT_LINE_ENCODING":
                problems.append(_problem(line.number, None, "encoding",
                                         word('runtime.scope.draft.fix.encoding', line=line.number)))
            else:
                problems.append(_problem(line.number, None, "json", word(
                    'runtime.scope.draft.fix.json', line=line.number, reason=error.get("reason") or "")))
            continue
        problems += _field_problems(line, lines)
        if line.key is not None:
            by_key.setdefault(line.key, []).append(line)
        spec = _definition(line, problems)
        if spec is not None:
            specs[line.number] = spec
    for key, holders in by_key.items():
        for line in holders[1:]:
            problems.append(_problem(line.number, key, "key_duplicate",
                                     word('runtime.scope.draft.fix.key_duplicate', line=line.number,
                                          example=new_key(lines))))
    rows = plan_tasks(conn, draft)
    tasks = {row["id"]: row for row in rows}
    sequence, unplaced = placed(lines, [row["id"] for row in rows])
    for line in lines:
        reason = unplaced.get(line.number)
        if reason == "anchor_unknown":
            problems.append(_problem(line.number, line.key, reason, word(
                'runtime.scope.draft.fix.anchor_unknown', line=line.number, after=(line.fields or {}).get("after"))))
        elif reason is not None:
            problems.append(_problem(line.number, line.key, reason,
                                     word('runtime.scope.draft.fix.anchor_unplaced', line=line.number)))
    problems += _target_problems(sequence, specs, tasks)
    problems += _partner_problems(lines, specs, tasks)
    return sorted(problems, key=lambda item: (item["line"] is None, item["line"] or 0))


def state(lines: list[Line], problems: list[dict[str, Any]]) -> dict[str, Any]:
    """The task count, the problem count and the first line with a problem, with the sentence every answer ends with."""

    numbered = sorted({problem["line"] for problem in problems if problem["line"] is not None})
    following = numbered[0] if numbered else None
    if not problems:
        text = word('runtime.scope.draft.state_clean', tasks=len(lines))
    elif following is None:
        text = word('runtime.scope.draft.state_unlined', tasks=len(lines), problems=len(problems))
    else:
        text = word('runtime.scope.draft.state', tasks=len(lines), problems=len(problems), line=following)
    return {"tasks": len(lines), "problems": len(problems), "next_problem_line": following, "state": text}


__all__ = ["check", "plan_tasks", "state"]
