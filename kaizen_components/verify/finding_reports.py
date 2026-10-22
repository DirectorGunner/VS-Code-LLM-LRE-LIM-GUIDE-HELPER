"""Bound what a check answer carries, and put the rest in a file under the work tree.

A check that finds one thing states it in the answer. A check that finds two hundred states two
hundred, and the answer stops being a result: the counts that would have been actionable are buried
in the list that summarizes them, and nothing reads either. Past a declared threshold the findings
go to a file and the answer carries the counts and the path to it.

The threshold is declared in configuration.toml, because the number is the operator's to set and a
number written here would be invisible to them.

The file lands in its own work directory, named for the minute it was allocated and the subject it
reports, through the same allocator every other ordinary work directory comes from. A report is
written only when the answer says it was, and the answer names it only when it exists, so a reader
is never sent to a path nothing was put at.
"""

from __future__ import annotations

from typing import Any, Mapping

from kaizen_components.json_text import json_text
from kaizen_components import configuration_settings
from kaizen_components.paths import operation_task_dir, stored_path

THRESHOLD_KEY = "cli.audit_report_finding_threshold"
REPORT_FILENAME = "findings.json"


def threshold() -> int:
    """Findings one answer may carry before the whole list goes to a file instead; zero sends every finding."""

    return configuration_settings.count(THRESHOLD_KEY, leaf="verify audit")


def write_report(subject: str, document: Mapping[str, Any]) -> str:
    """Write one report under its own work directory and return its tool-root-relative path."""

    path = operation_task_dir(subject) / REPORT_FILENAME
    path.write_bytes(json_text(document, indent=2).encode("utf-8"))
    return stored_path(path)


def bounded(answer: dict[str, Any], *, subject: str, keys: tuple[str, ...],
            forced: bool) -> dict[str, Any]:
    """The answer with its findings inline, or with the whole answer written to a file instead.

    A check can answer with more than one list, one per kind of finding it makes, so the count is
    the sum over every list it names. That count is read once and decides both halves of the
    result, so the answer cannot say the findings are in a file that was never written, or carry
    lists it also reported as too long.
    """

    for key in keys:
        if not isinstance(answer.get(key), list):
            raise AssertionError(f"a bounded answer names a list of findings at {key}, "
                                 f"not {type(answer.get(key)).__name__}")
    total = sum(len(answer[key]) for key in keys)
    limit = threshold()
    if total <= limit and not forced:
        return answer
    reported = {name: value for name, value in answer.items() if name not in keys}
    reported["reported"] = total
    reported["threshold"] = limit
    reported["report"] = write_report(subject, answer)
    return reported


__all__ = ["REPORT_FILENAME", "THRESHOLD_KEY", "bounded", "threshold", "write_report"]
