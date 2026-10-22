"""The scope plan draft_ verbs that edit, judge, show and repair a draft; draft_promote lives in draft_promote.

Every verb reads the draft fresh from its file, so a hand edit or a script between two calls is never lost, and every
answer ends with the draft's state: its task count, its problem count and the line of the next problem.
"""
from __future__ import annotations

from typing import Any

from kaizen_components.db import read_retry
from kaizen_components.denials import KaizenDenied
from kaizen_components.language_text import command, word
from kaizen_components.plan_task_support import validate_task_text
from kaizen_components.planning_support import reject_unknown
from kaizen_components.scope.draft_check import check, plan_tasks, state
from kaizen_components.scope.draft_file import (
    FIRST, REVIEW, TASK_FIELDS, Draft, Line, locate, new_key, placed, read_lines, render, write_lines,
)

_ADD_FIELDS = (*TASK_FIELDS, "key")


def open_draft(record_id: str) -> tuple[Draft, list[Line], bytes]:
    draft = read_retry(lambda conn: locate(conn, record_id))
    lines, raw = read_lines(draft.path)
    return draft, lines, raw


def answer(record_id: str, draft: Draft, lines: list[Line] | None = None, **fields: Any) -> dict[str, Any]:
    """The verb's answer: the draft, what the verb did, and the state line, read from the file as it now stands."""

    if lines is None:
        lines, raw = read_lines(draft.path)
    else:
        raw = draft.path.read_bytes() if draft.path.exists() else b""
    problems = read_retry(lambda conn: check(conn, draft, lines, raw))
    return {"status": "OK", "id": record_id, "draft": draft.shown, "plan_id": draft.plan_id, **fields,
            **state(lines, problems)}


def _unknown_key(key: str) -> KaizenDenied:
    return KaizenDenied(
        "DENIED_DRAFT_KEY_UNKNOWN",
        {"key": key, "required_action": word('runtime.scope.draft.key_unknown', line_key=key,
                                             command_show=f"kaizen.py {command('scope', 'plan', 'draft_show')}")},
        exit_code=2,
    )


def _line(lines: list[Line], payload: dict[str, Any]) -> Line:
    key = payload.get("key")
    if not isinstance(key, str) or not key.strip():
        raise KaizenDenied("DENIED_REQUIRED_FIELDS", {"fields": ["key"], "required_action": word(
            'runtime.scope.plan.required_fields', fields="key")}, exit_code=2)
    for line in lines:
        if line.key == key.strip():
            return line
    raise _unknown_key(key.strip())


def _after(payload: dict[str, Any], line_key: str | None) -> str:
    after = payload.get("after")
    if not isinstance(after, str) or not after.strip():
        raise KaizenDenied("DENIED_REQUIRED_FIELDS", {"fields": ["after"], "required_action": word(
            'runtime.scope.draft.after_required', first=FIRST)}, exit_code=2)
    if line_key is not None and after.strip() == line_key:
        raise KaizenDenied("DENIED_FIELD_VALUE", {"field": "after", "value": after, "required_action": word(
            'runtime.scope.draft.after_self', first=FIRST)}, exit_code=2)
    return after.strip()


def add(record_id: str, payload: dict[str, Any], *, insert: bool = False) -> dict[str, Any]:
    """Append a line, or with insert one placed after its anchor. Sending the same fields again keeps one line."""

    reject_unknown(payload, (*_ADD_FIELDS, "after") if insert else _ADD_FIELDS)
    fields = {name: payload[name] for name in TASK_FIELDS if name in payload}
    validate_task_text(fields)
    draft, lines, _raw = open_draft(record_id)
    if insert:
        fields["after"] = _after(payload, payload.get("key"))
    for line in lines:
        if line.fields is not None and {name: line.fields.get(name) for name in (*TASK_FIELDS, "after")} == {
                name: fields.get(name) for name in (*TASK_FIELDS, "after")}:
            return answer(record_id, draft, lines, key=line.key, line=line.number, unchanged=True)
    key = payload.get("key")
    if key is not None and any(line.key == key for line in lines):
        holder = next(line for line in lines if line.key == key)
        raise KaizenDenied("DENIED_DRAFT_KEY_EXISTS", {"key": key, "line": holder.number, "required_action": word(
            'runtime.scope.draft.key_exists', line_key=key, line=holder.number)}, exit_code=2)
    key = key or new_key(lines)
    number = max((line.number for line in lines), default=0) + 1
    lines.append(Line(number, "", {"key": key, **fields}))
    draft.folder.mkdir(parents=True, exist_ok=True)
    write_lines(draft.path, lines)
    return answer(record_id, draft, key=key, line=len(lines))


def revise(record_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Change the named fields of one line; an empty text removes an optional field."""

    reject_unknown(payload, ("key", *TASK_FIELDS))
    validate_task_text({name: payload[name] for name in TASK_FIELDS if name in payload})
    draft, lines, _raw = open_draft(record_id)
    line = _line(lines, payload)
    for name in TASK_FIELDS:
        if name in payload:
            if payload[name] == "" and name in ("body", "destination"):
                line.parsed.pop(name, None)
            else:
                line.parsed[name] = payload[name]
    write_lines(draft.path, lines)
    return answer(record_id, draft, key=line.key)


def remove(record_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    reject_unknown(payload, ("key",))
    draft, lines, _raw = open_draft(record_id)
    line = _line(lines, payload)
    lines.remove(line)
    write_lines(draft.path, lines)
    return answer(record_id, draft, key=line.key, removed=True)


def move(record_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    reject_unknown(payload, ("key", "after"))
    draft, lines, _raw = open_draft(record_id)
    line = _line(lines, payload)
    line.parsed["after"] = _after(payload, line.key)
    write_lines(draft.path, lines)
    return answer(record_id, draft, key=line.key, after=line.parsed["after"])


def check_draft(record_id: str) -> dict[str, Any]:
    draft, lines, raw = open_draft(record_id)
    problems = read_retry(lambda conn: check(conn, draft, lines, raw))
    return {"status": "OK", "id": record_id, "draft": draft.shown, "plan_id": draft.plan_id, "problem_list": problems,
            **state(lines, problems)}


def _problem_text(problem: dict[str, Any]) -> str:
    if problem["line"] is None:
        return word('runtime.scope.draft.review.problem_unlined', rule=problem["rule"], fix=problem["fix"])
    if problem["key"] is None:
        return word('runtime.scope.draft.review.problem_unkeyed', line=problem["line"], rule=problem["rule"],
                    fix=problem["fix"])
    return word('runtime.scope.draft.review.problem', line=problem["line"], line_key=problem["key"],
                rule=problem["rule"], fix=problem["fix"])


def _review(draft: Draft, lines: list[Line], problems: list[dict[str, Any]], rows: list[dict[str, Any]]) -> str:
    """The review page: the state, every problem, and every line in promote order, one paragraph per line."""

    summary = state(lines, problems)
    out = [f"# {word('runtime.scope.draft.review.title', draft=draft.shown)}", "", summary["state"], ""]
    if problems:
        out += [f"## {word('runtime.scope.draft.review.problems')}", ""]
        out += ["- " + _problem_text(problem) for problem in problems]
        out.append("")
    out += [f"## {word('runtime.scope.draft.review.tasks')}", ""]
    tasks = {row["id"]: row for row in rows}
    sequence, _unplaced = placed(lines, [row["id"] for row in rows])
    place = 0
    previous: dict[str, Any] | None = None
    for kind, item in sequence:
        if kind == "task":
            previous = tasks[item]
            continue
        place += 1
        fields = item.fields
        out += [f"### {place}. {fields.get('title', '')}", ""]
        if previous is not None:
            out += [word('runtime.scope.draft.review.after_task', task_number=previous["task_number"],
                         task_id=previous["id"]), ""]
        out += [word('runtime.scope.draft.review.details', line=item.number, line_key=item.key,
                     action=fields.get("action", ""), target=fields.get("target", "")), ""]
        if fields.get("destination"):
            out += [word('runtime.scope.draft.review.destination', destination=fields["destination"]), ""]
        out += [fields.get("summary", ""), ""]
        if fields.get("body"):
            out += [fields["body"], ""]
        previous = None
    broken = [line for line in lines if line.fields is None]
    for line in broken:
        out += [f"- {word('runtime.scope.draft.review.broken', line=line.number)}: {render(line)}"]
    return "\n".join(out).rstrip("\n") + "\n"


def show(record_id: str) -> dict[str, Any]:
    """Write DRAFT_REVIEW.md beside the draft for the owner to read, and answer its path."""

    draft, lines, raw = open_draft(record_id)

    def read(conn: Any) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        return check(conn, draft, lines, raw), plan_tasks(conn, draft)

    problems, rows = read_retry(read)
    draft.folder.mkdir(parents=True, exist_ok=True)
    page = draft.folder / REVIEW
    page.write_bytes(_review(draft, lines, problems, rows).encode("utf-8"))
    return {"status": "OK", "id": record_id, "draft": draft.shown, "plan_id": draft.plan_id,
            "review": f"{draft.work_path}/{REVIEW}", **state(lines, problems)}


def fix(record_id: str) -> dict[str, Any]:
    """Repair what needs no judgment: carriage returns, a byte order mark, and lines without a key. A line that does
    not parse is left exactly as written for its author to repair."""

    draft, lines, raw = open_draft(record_id)
    line_endings = raw.count(b"\r")
    byte_order_mark = int(raw.startswith(b"\xef\xbb\xbf"))
    keys = 0
    for line in lines:
        if line.fields is not None and "key" not in line.fields:
            line.fields["key"] = new_key(lines)
            keys += 1
    if line_endings or byte_order_mark or keys:
        write_lines(draft.path, lines)
    return answer(record_id, draft, line_endings=line_endings, byte_order_mark=byte_order_mark, keys_assigned=keys,
                  repaired=word('runtime.scope.draft.fixed', line_endings=line_endings, bom=byte_order_mark,
                                keys=keys))


__all__ = ["add", "answer", "check_draft", "fix", "move", "open_draft", "remove", "revise", "show"]
