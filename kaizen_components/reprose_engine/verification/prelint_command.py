"""Lint one packet's span rewrites from the command line, or backtest the span prelint on a labeled set.

Usage:
  prelint_command.py check --packet <packet.json> --patches <patches.json> [--json]
  prelint_command.py backtest --dataset <labeled.jsonl> [--json]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from kaizen_components.paths import shown_error
from kaizen_components.json_text import json_text
from kaizen_components.language_text import word
from .. import serialization
from .prelint import PrelintError, lint_span


def _load_json(path: Path):
    """Return one packet or attempt file's JSON value."""

    return serialization.load_json(path)


def _normalise_assignment_packet(value):
    if not isinstance(value, dict):
        raise PrelintError("packet must be a JSON object")
    has_nested = "files" in value
    has_direct = "rel" in value or "spans" in value
    if has_nested and has_direct:
        raise PrelintError("packet is ambiguous: use either direct fields or files[0]")
    if has_nested:
        files = value["files"]
        if not isinstance(files, list) or len(files) != 1 or not isinstance(files[0], dict):
            raise PrelintError("coordinator packet must contain exactly one file object")
        assignment = files[0]
    elif has_direct:
        assignment = value
    else:
        raise PrelintError("packet must contain rel and spans, directly or in files[0]")

    rel = assignment.get("rel")
    spans = assignment.get("spans")
    if not isinstance(rel, str) or not rel:
        raise PrelintError("packet rel must be a nonempty string")
    if not isinstance(spans, list):
        raise PrelintError("packet spans must be an ordered array")
    seen: set[str] = set()
    for index, span in enumerate(spans):
        if not isinstance(span, dict):
            raise PrelintError(f"packet span {index} must be an object")
        span_id = span.get("span_id")
        text = span.get("text")
        if not isinstance(span_id, str) or not span_id:
            raise PrelintError(f"packet span {index} has no valid span_id")
        if span_id in seen:
            raise PrelintError(f"packet contains duplicate span_id: {span_id}")
        if not isinstance(text, str):
            raise PrelintError(f"packet span {span_id} has no text")
        seen.add(span_id)
    return {"rel": rel, "spans": spans}


def _normalise_patches(value):
    if not isinstance(value, dict) or set(value) != {"patches"}:
        raise PrelintError("patch file must contain exactly the top-level key 'patches'")
    patches = value["patches"]
    if not isinstance(patches, list):
        raise PrelintError("patches must be an ordered array")
    for index, patch in enumerate(patches):
        if not isinstance(patch, dict):
            raise PrelintError(f"patch {index} must be an object")
        if set(patch) != {"span_id", "replacement_text"}:
            raise PrelintError(
                f"patch {index} must contain exactly span_id and replacement_text"
            )
        if not isinstance(patch["span_id"], str) or not patch["span_id"]:
            raise PrelintError(f"patch {index} has no valid span_id")
        if not isinstance(patch["replacement_text"], str):
            raise PrelintError(f"patch {index} replacement_text must be a string")
    return patches


def cmd_check(args: argparse.Namespace) -> int:
    packet = _normalise_assignment_packet(_load_json(Path(args.packet)))
    patches = _normalise_patches(_load_json(Path(args.patches)))
    spans = {s["span_id"]: s for s in packet["spans"]}
    report = {
        "rel": packet["rel"],
        "scope": "span-semantics-only",
        "fidelity_checked": False,
        "warnings": [],
        "notes": [],
        "clean_spans": 0,
    }
    for patch in patches:
        span = spans.get(patch.get("span_id"))
        if span is None:
            report["warnings"].append(
                {"span_id": patch.get("span_id"), "code": "UNKNOWN_SPAN", "detail": word('runtime.reprose_engine.answer.not_in_packet')}
            )
            continue
        result = lint_span(
            span["text"], patch["replacement_text"],
            run_words=args.run_words, include_fidelity=False,
        )
        for f in result["warnings"]:
            report["warnings"].append({"span_id": patch["span_id"], **f})
        for f in result["notes"]:
            report["notes"].append({"span_id": patch["span_id"], **f})
        if not result["warnings"] and not result["notes"]:
            report["clean_spans"] += 1
    report["warned_spans"] = len({f["span_id"] for f in report["warnings"]})
    out = json_text(report, indent=None if args.json else 2)
    print(out)
    return 0 if not report["warnings"] else 1


def cmd_backtest(args: argparse.Namespace) -> int:
    rows = []
    with open(args.dataset, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    stats = {
        "review-fail": {"total": 0, "warned": 0, "noted": 0},
        "review-pass": {"total": 0, "warned": 0, "noted": 0},
        "det-reject": {"total": 0, "warned": 0, "noted": 0},
    }
    by_code: dict[str, dict[str, int]] = {}
    file_level: dict[tuple[str, str], bool] = {}
    for row in rows:
        if not row.get("replacement_available", True):
            continue
        label = row["label"]
        if label not in stats:
            continue
        result = lint_span(row["source_text"], row["replacement_text"])
        stats[label]["total"] += 1
        if result["warnings"]:
            stats[label]["warned"] += 1
        if result["notes"]:
            stats[label]["noted"] += 1
        for f in result["warnings"]:
            by_code.setdefault(f["code"], {"review-fail": 0, "review-pass": 0, "det-reject": 0})
            by_code[f["code"]][label] += 1
        key = (row["rel"], label)
        file_level[key] = file_level.get(key, False) or bool(result["warnings"])
    file_stats = {"review-fail": {"total": 0, "warned": 0}, "review-pass": {"total": 0, "warned": 0}}
    for (rel, label), warned in file_level.items():
        if label in file_stats:
            file_stats[label]["total"] += 1
            if warned:
                file_stats[label]["warned"] += 1
    result = {"span_level": stats, "file_level_warnings": file_stats, "warnings_by_code": by_code}
    print(json_text(result, indent=2))
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="reprose-prelint", description=(__doc__ or "").split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser(
        "check", help="lint span-local semantics; coordinator checks unit fidelity"
    )
    check.add_argument("--packet", required=True)
    check.add_argument("--patches", required=True)
    check.add_argument("--run-words", type=int, default=13)
    check.add_argument("--json", action="store_true")
    back = sub.add_parser("backtest", help="measure catch rates on a labeled dataset")
    back.add_argument("--dataset", required=True)
    back.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.command == "check":
            return cmd_check(args)
        return cmd_backtest(args)
    except (OSError, UnicodeError, json.JSONDecodeError, PrelintError) as exc:
        print(f"prelint error: {shown_error(exc)}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
