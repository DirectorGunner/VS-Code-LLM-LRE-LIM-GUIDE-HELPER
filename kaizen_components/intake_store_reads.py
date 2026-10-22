"""Bounded structured-source selection and independent source-asset rechecks."""
from __future__ import annotations

from decimal import Decimal, InvalidOperation

from .hashing import file_sha256
from .intake_store import deny, safe_path, validate_package
from .denials import KaizenDenied
from .paths import DATA_ROOT


def _time(value):
    try:
        if isinstance(value, bool):
            raise ValueError
        result = Decimal(str(value))
        if not result.is_finite() or result < 0:
            raise ValueError
        return result
    except (InvalidOperation, ValueError, TypeError):
        deny("DENIED_INTAKE_SELECTOR", "selector")


def select_units(package, offset=0, limit=50, kind=None, text=None, at_seconds=None):
    validate_package(package)
    if (type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 500
            or kind not in (None, "caption", "frame") or text is not None and not isinstance(text, str)):
        deny("DENIED_INTAKE_SELECTOR", "selector")
    at = _time(at_seconds) if at_seconds is not None else None
    matches = []
    for unit in package["units"]:
        if kind is not None and unit["kind"] != kind:
            continue
        if text is not None and text.casefold() not in (unit["text"] or "").casefold():
            continue
        if at is not None:
            if unit["start_seconds"] is None:
                continue
            start = _time(unit["start_seconds"])
            if unit["kind"] == "frame":
                if at != start:
                    continue
            elif unit["end_seconds"] is None or not start <= at < _time(unit["end_seconds"]):
                continue
        matches.append(dict(unit))
    result: dict[str, object] = {"units": matches[offset:offset + limit]}
    if offset + limit < len(matches):
        result["next_offset"] = offset + limit
    return result


def verify_assets(package):
    """Recheck each asset beneath the selected project's data root, where the parser read it, reporting what changed."""
    validate_package(package)
    findings = []
    for asset in package["assets"]:
        try:
            path = safe_path(asset["path"], DATA_ROOT)
            if not path.exists():
                findings.append({"path": asset["path"], "observed": "missing"})
                continue
            if not path.is_file():
                findings.append({"path": asset["path"], "observed": "unreadable"})
                continue
            actual = file_sha256(path)
            actual_bytes = path.stat().st_size
            if actual != asset["sha256"] or actual_bytes != asset["byte_count"]:
                findings.append({"path": asset["path"], "observed": "changed", "expected_sha256": asset["sha256"],
                                 "actual_sha256": actual, "expected_bytes": asset["byte_count"], "actual_bytes": actual_bytes})
        except KaizenDenied as error:
            findings.append({"path": asset["path"], "observed": "unsafe_path", "code": error.code})
        except OSError:
            findings.append({"path": asset["path"], "observed": "unreadable"})
    return findings
