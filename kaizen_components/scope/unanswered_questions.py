"""Read open-question snapshots, page terminal output, and export exclusive reports."""

from __future__ import annotations

import hashlib
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, NoReturn

from kaizen_components import paths
from kaizen_components.db import fetch_all
from kaizen_components.denials import KaizenDenied
from kaizen_components.output import _safe_print
from kaizen_components.savmi.catalogue import canonical, flag_words, surface, word
from kaizen_components.scope.plan_qa_records import _ROW_SELECT, _row_record

# SQLite binds LIMIT as a signed 64-bit integer; this is a storage type boundary.
_MAX_COUNT = (1 << 63) - 1
_PAGE_SIZE = 10


def _deny(code: str, key: str, **fields: Any) -> NoReturn:
    values = {**fields, **flag_words()}
    raise KaizenDenied(
        code, {**fields, "message": word(key.replace("deny.", "error.", 1), **values),
               "required_action": word(key, **values)}, exit_code=2,
    )


def _reason(error: BaseException) -> str:
    """The error's own description without the file name an OSError's text repeats."""
    return getattr(error, "strerror", None) or type(error).__name__


def _selection_denial(code: str, key: str, **fields: Any) -> NoReturn:
    example = word(
        "example.unanswered_outputfile", family=surface("family", "scope"), area=surface("area", "answer"),
        verb=surface("verb", "unanswered"), current=word("unanswered_order.current"), **flag_words(),
    )
    _deny(code, key, field=word("flag.outputfile"), example=example, **fields)


def _selection(options: dict) -> tuple[int | None, str]:
    if "--outputfile" not in options:
        return None, "current"
    pair = options["--outputfile"]
    if not isinstance(pair, (tuple, list)) or len(pair) != 2 or not all(isinstance(value, str) for value in pair):
        _selection_denial("DENIED_UNANSWERED_OUTPUTFILE", "deny.unanswered_outputfile")
    count_text, order_text = pair
    significant = count_text.lstrip("0")
    maximum = str(_MAX_COUNT)
    if (not count_text.isascii() or not count_text.isdecimal() or not significant
            or len(significant) > len(maximum)
            or (len(significant) == len(maximum) and significant > maximum)):
        _selection_denial("DENIED_UNANSWERED_COUNT", "deny.unanswered_count", value=count_text, maximum=_MAX_COUNT)
    order = canonical("unanswered_order", order_text, ("current", "oldest"))
    if order is None:
        _selection_denial("DENIED_UNANSWERED_ORDER", "deny.unanswered_order", value=order_text,
                          current=word("unanswered_order.current"), oldest=word("unanswered_order.oldest"))
    return int(significant), order


def _snapshot(order: str, count: int | None, observed_at: str) -> dict:
    direction = "DESC" if order == "current" else "ASC"
    sql = (f"SELECT {_ROW_SELECT} FROM plan_qa q WHERE q.status = 'open' "
           "AND EXISTS (SELECT 1 FROM question_anchor a WHERE a.id = q.record_id) "
           f"ORDER BY q.created_at {direction}, q.id {direction}")
    rows = fetch_all(sql + (" LIMIT ?" if count is not None else ""), (count,) if count is not None else ())
    records = [_row_record(row) for row in rows]
    return {"status": "OK", "records": records, "count": len(records), "order": order,
            "observed_at": observed_at, "source_data_root": paths.shown_path(paths.DATA_ROOT)}


def _question(record: dict, number: int) -> str:
    return "\n".join((
        word("unanswered.question", number=number, id=record["id"]),
        word("unanswered.parent", record_id=record["record_id"]),
        word("unanswered.asked", created_at=record["created_at"]),
        "", record["question"],
    ))


def _display(snapshot: dict) -> int:
    records = snapshot["records"]
    shown = 0
    interactive = sys.stdin.isatty() and sys.stdout.isatty()
    try:
        _safe_print(word("unanswered.heading"))
        _safe_print(word("unanswered.observed", observed_at=snapshot["observed_at"]))
        _safe_print(word("unanswered.source", source_data_root=snapshot["source_data_root"]))
        if not records:
            _safe_print(word("unanswered.empty"))
        while shown < len(records):
            stop = min(shown + _PAGE_SIZE, len(records)) if interactive else len(records)
            for record in records[shown:stop]:
                _safe_print("\n" + _question(record, shown + 1))
                shown += 1
            if shown == len(records):
                break
            while True:
                answer = input(word(
                    "unanswered.prompt", shown=shown, count=len(records),
                    next_token=word("unanswered.next_token"), exit_token=word("unanswered.exit_token"),
                )).strip().casefold()
                if answer == word("unanswered.exit_token").casefold():
                    return shown
                if not answer or answer == word("unanswered.next_token").casefold():
                    break
    except (KeyboardInterrupt, EOFError):
        pass
    return shown


def _report(snapshot: dict, requested_count: int) -> str:
    lines = [
        "# " + word("unanswered.heading"), "",
        word("unanswered.observed", observed_at=snapshot["observed_at"]),
        word("unanswered.source", source_data_root=snapshot["source_data_root"]),
        word("unanswered.report_count", count=snapshot["count"], requested_count=requested_count),
        word("unanswered.order", order=word("unanswered_order." + snapshot["order"])), "",
    ]
    if not snapshot["records"]:
        lines.append(word("unanswered.empty"))
    for number, record in enumerate(snapshot["records"], 1):
        lines.extend(("## " + _question(record, number), ""))
    return ("\n".join(lines).rstrip("\n") + "\n").replace("\r\n", "\n").replace("\r", "\n")


def _check_destination(target: Path) -> None:
    try:
        root = paths.TOOL_ROOT.resolve()
        generation = (paths.TOOL_ROOT / "generation").resolve()
        reports = (paths.TOOL_ROOT / "generation" / "reports").resolve()
        if (generation == root / "generation" and reports == generation / "reports"
                and target.parent.resolve() == reports
                and (os.path.lexists(target) or target.resolve().parent == reports)):
            return
    except (OSError, RuntimeError):
        pass
    _deny("DENIED_UNANSWERED_REPORT_PATH", "deny.unanswered_report_path", path=paths.shown_path(target))


def _remove_partial(target: Path, identity: os.stat_result) -> None:
    try:
        current = target.lstat()
    except FileNotFoundError:
        return
    if (current.st_dev, current.st_ino) == (identity.st_dev, identity.st_ino):
        target.unlink()
        try:
            remaining = target.lstat()
        except FileNotFoundError:
            return
        if (remaining.st_dev, remaining.st_ino) == (identity.st_dev, identity.st_ino):
            _deny("DENIED_UNANSWERED_REPORT_WRITE", "deny.unanswered_report_write",
                  path=paths.shown_path(target), reason=word("unanswered.cleanup_failed"))


def _write_report(target: Path, body: str) -> bool:
    _check_destination(target)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        _check_destination(target)
    except OSError as error:
        _deny("DENIED_UNANSWERED_REPORT_WRITE", "deny.unanswered_report_write", path=paths.shown_path(target), reason=_reason(error))
    if os.path.lexists(target):
        return False
    try:
        handle = target.open("x", encoding="utf-8", newline="\n")
    except FileExistsError:
        return False
    except OSError as error:
        if os.path.lexists(target):
            return False
        _deny("DENIED_UNANSWERED_REPORT_WRITE", "deny.unanswered_report_write", path=paths.shown_path(target), reason=_reason(error))
    identity = None
    try:
        try:
            descriptor = handle.fileno()
            try:
                identity = os.fstat(descriptor)
            except (OSError, KeyboardInterrupt, SystemExit) as identity_error:
                identity = os.stat(descriptor)
                if not isinstance(identity_error, OSError):
                    raise
            handle.write(body)
        finally:
            handle.close()
    except BaseException as error:
        if identity is None:
            _deny("DENIED_UNANSWERED_REPORT_WRITE", "deny.unanswered_report_unidentified",
                  path=paths.shown_path(target), reason=_reason(error))
        _remove_partial(target, identity)
        if isinstance(error, OSError):
            _deny("DENIED_UNANSWERED_REPORT_WRITE", "deny.unanswered_report_write", path=paths.shown_path(target), reason=_reason(error))
        raise
    return True


def execute(options: dict) -> dict:
    """Serve one immutable read snapshot; no prompt retains a database connection."""
    requested_count, order = _selection(options)
    observed = datetime.now(timezone.utc)
    snapshot = _snapshot(order, requested_count, observed.isoformat())
    if requested_count is not None:
        body = _report(snapshot, requested_count)
        sequence = 1
        while True:
            target = paths.TOOL_ROOT / "generation" / "reports" / (
                f"{observed:%Y%m%d%H%M%S}_{sequence}_unanswered_questions_{order}.md")
            if _write_report(target, body):
                break
            sequence += 1
        return {**snapshot, "requested_count": requested_count, "path": paths.shown_path(target),
                "sha256": hashlib.sha256(body.encode("utf-8")).hexdigest(),
                "message": word("unanswered.saved", count=snapshot["count"], path=paths.shown_path(target))}
    if options.get("--output_json"):
        return snapshot
    shown = _display(snapshot)
    return {**snapshot, "shown": shown,
            "message": word("unanswered.summary", shown=shown, count=snapshot["count"])}
