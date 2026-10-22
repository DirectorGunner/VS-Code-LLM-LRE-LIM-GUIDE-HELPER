"""Batch input: many requests of one effect leaf in one call, from a file holding one strict JSON object per line.

Every line is checked against the leaf's declared fields before any line is applied, so a malformed file writes
nothing. Each line then runs through the leaf's own single-call function in its own write, and the batch stops at the
first refused line: the lines before it stay written, and the answer carries the refusal and the lines not attempted
in the form they were written, so they can be sent again as a new batch after the fix.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from kaizen_components.denials import KaizenDenied
from kaizen_components.language_text import word
from kaizen_components.paths import read_text_file, resolve_declared_path, shown_error, shown_path
from kaizen_components.planning_support import _PAYLOAD_MAX_BYTES, strict_json_object
from kaizen_components.savmi.catalogue import surface
from kaizen_components.savmi.input_translation import BATCH_ID_FIELDS, normalize_batch_line
from kaizen_components.savmi.leaf_inputs import LEAF_INPUTS

# The flags of a single call, each refused beside --batch so one invocation has one source of requests.
_SINGLE_CALL_FLAGS = ("--id", "--input_json", "--set")

Apply = Callable[[str, dict[str, Any]], dict[str, Any]]
# Called with the checked requests, (line number, record id, payload, line as written) each, after every line is checked
# and before any is applied, so a refusal it raises writes nothing.
Before = Callable[[list[tuple[int, str, dict[str, Any], dict[str, Any]]]], None]


def run_batch(leaf, options: dict, apply: Apply, *, before: Before | None = None) -> dict[str, Any]:
    """Check every line of the --batch file, run before on the checked requests when given, then apply each through
    apply(record id, payload), stopping at the first refused line."""

    used = [flag for flag in _SINGLE_CALL_FLAGS if options.get(flag)]
    if used:
        raise KaizenDenied(
            "DENIED_PAYLOAD_CHANNEL_CONFLICT",
            {"flags": ["--batch", *used], "required_action": word("request.batch_conflict")},
            exit_code=2,
        )
    shown, lines = _lines(options["--batch"])
    requests = _checked(leaf, shown, lines)
    if before is not None:
        before(requests)
    results: list[dict[str, Any]] = []
    for index, (number, record_id, payload, authored) in enumerate(requests):
        try:
            answer = apply(record_id, payload)
        except KaizenDenied as denied:
            raise _stopped(shown, results, (number, authored), denied.payload(), denied.exit_code,
                           requests[index + 1:]) from denied
        except Exception as error:  # noqa: BLE001 - the lines before it are written, so the answer must say so
            refusal = {"status": "ERROR", "code": "ERROR_UNEXPECTED", "message": shown_error(error)}
            raise _stopped(shown, results, (number, authored), refusal, 1, requests[index + 1:]) from error
        results.append({"line": number, **{name: value for name, value in answer.items() if name != "status"}})
    written, unchanged = _counts(results)
    return {"status": "OK", "batch": shown, "lines": len(requests), "results": results, "written": written,
            "unchanged": unchanged,
            "summary": word("runtime.savmi.batch.done", written=written, unchanged=unchanged, lines=len(requests))}


def _lines(raw_path: str) -> tuple[str, list[tuple[int, str]]]:
    """The batch file's shown path and its nonblank lines with their line numbers, under the payload file bound."""

    shown = shown_path(resolve_declared_path(raw_path))
    try:
        size = Path(raw_path).stat().st_size
    except OSError:
        size = None
    if size is not None and size > _PAYLOAD_MAX_BYTES:
        raise KaizenDenied("DENIED_PAYLOAD_TOO_LARGE", {"bytes": size, "maximum_bytes": _PAYLOAD_MAX_BYTES},
                           exit_code=2)
    lines = [(number, text.rstrip("\r")) for number, text in enumerate(read_text_file(raw_path).split("\n"), 1)
             if text.strip()]
    if not lines:
        raise KaizenDenied("DENIED_BATCH_EMPTY", {"batch": shown, "required_action": word("runtime.savmi.batch.empty")},
                           exit_code=2)
    return shown, lines


def _checked(leaf, shown: str, lines: list[tuple[int, str]]) -> list[tuple[int, str, dict[str, Any], dict[str, Any]]]:
    """Each line as (line number, record id, payload, line as written), or a refusal naming every bad line."""

    key = (leaf.family, leaf.area, leaf.verb)
    id_field = BATCH_ID_FIELDS[key]
    declared = LEAF_INPUTS[key]
    required = [name for name, _ in declared.required]
    allowed = {name for name, _ in (*declared.required, *declared.optional)}
    requests, problems = [], []
    for number, text in lines:
        try:
            authored = strict_json_object(text)
        except KaizenDenied as denied:
            reason = denied.fields.get("reason") or denied.fields.get("required_action") or denied.code
            problems.append({"line": number, "problem": "json",
                             "message": word("runtime.savmi.batch.line_json", reason=reason)})
            continue
        try:
            line = normalize_batch_line(leaf, authored, number)
        except KaizenDenied as denied:
            problems.append({"line": number, "problem": "translation", "code": denied.code,
                             "message": denied.fields.get("required_action", denied.code)})
            continue
        found = len(problems)
        record_id = line.pop(id_field, None)
        if not isinstance(record_id, str) or not record_id.strip():
            problems.append({"line": number, "problem": "id",
                             "message": word("runtime.savmi.batch.line_id", field=surface("field", id_field))})
        unknown = sorted(set(line) - allowed)
        if unknown:
            problems.append({"line": number, "problem": "fields", "fields": unknown,
                             "message": word("runtime.savmi.batch.line_fields", fields=", ".join(unknown))})
        missing = [surface("field", name) for name in required if name not in line]
        if missing:
            problems.append({"line": number, "problem": "required", "fields": missing,
                             "message": word("runtime.savmi.batch.line_required", fields=", ".join(missing))})
        if len(problems) == found:
            requests.append((number, record_id, line, authored))
    if problems:
        raise KaizenDenied("DENIED_BATCH_LINES_INVALID",
                           {"batch": shown, "lines": problems,
                            "required_action": word("runtime.savmi.batch.lines_invalid")}, exit_code=2)
    return requests


def _counts(results: list[dict[str, Any]]) -> tuple[int, int]:
    unchanged = sum(1 for result in results if result.get("unchanged"))
    return len(results) - unchanged, unchanged


def _stopped(shown: str, results: list[dict[str, Any]], refused: tuple[int, dict[str, Any]], refusal: dict[str, Any],
             exit_code: int, rest: list[tuple[int, str, dict[str, Any], dict[str, Any]]]) -> KaizenDenied:
    """The refusal of a batch stopped at one line: what was written before it, the refusal, and what was not tried."""

    number, authored = refused
    written, unchanged = _counts(results)
    not_attempted = [{"line": line, "request": request} for line, _record_id, _payload, request in rest]
    return KaizenDenied("DENIED_BATCH_STOPPED", {
        "batch": shown, "line": number, "request": authored, "refusal": refusal, "results": results,
        "written": written, "unchanged": unchanged, "not_attempted": not_attempted,
        "summary": word("runtime.savmi.batch.stopped", written=written, unchanged=unchanged, line=number,
                        not_attempted=len(not_attempted)),
        "required_action": word("runtime.savmi.batch.stopped_action", line=number),
    }, exit_code=exit_code)
