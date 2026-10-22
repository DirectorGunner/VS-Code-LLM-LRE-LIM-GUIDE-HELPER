"""Read retained rejections through a held, bounded directory chain."""

from __future__ import annotations

import json
import stat
from contextlib import ExitStack
from hashlib import sha256
from pathlib import Path
from typing import Any, Iterable, Mapping, NoReturn

from kaizen_components.paths import shown_error, shown_path
from kaizen_components.language_text import word
from ..campaign.configuration import Campaign, PatchSubmission, PipelineError
from ..monitor.controller_bounds import ControllerError
from ..monitor.controller_publication_guard import GuardedDirectory, held_directory_guard


MAX_DIRECTORY_ENTRIES = 100_000
MAX_RECORD_BYTES = 32 * 1024 * 1024
MAX_AGGREGATE_READ_BYTES = 256 * 1024 * 1024


def _duplicate_rejecting_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    value: dict[str, Any] = {}
    for key, item in pairs:
        if key in value:
            raise ValueError(f"duplicate JSON key: {key}")
        value[key] = item
    return value


def _reject_constant(value: str) -> NoReturn:
    raise ValueError(f"non-finite JSON number: {value}")


def _strict_json(raw: bytes, path: Path) -> Any:
    try:
        return json.loads(
            raw.decode("utf-8", errors="strict"),
            object_pairs_hook=_duplicate_rejecting_object,
            parse_constant=_reject_constant,
        )
    except (RecursionError, UnicodeError, ValueError, json.JSONDecodeError) as exc:
        raise PipelineError(f"cannot load strict JSON from {shown_path(path)}: {shown_error(exc)}") from exc


def _relative_report_components(campaign: Campaign) -> tuple[str, ...]:
    root = Path(campaign.root)
    report = Path(campaign.report_root)
    try:
        relative = report.relative_to(root)
    except ValueError as exc:
        raise PipelineError("retained rejection root escapes the campaign root") from exc
    if not root.is_absolute() or not report.is_absolute() or not relative.parts or any(
        part in {"", ".", ".."} or "/" in part or "\\" in part
        for part in relative.parts
    ):
        raise PipelineError("retained rejection root is not a safe campaign child")
    return relative.parts


def _safe_components(parts: Iterable[str]) -> tuple[str, ...]:
    selected = tuple(parts)
    if not selected or any(
        not part or part in {".", ".."} or "/" in part or "\\" in part
        for part in selected
    ):
        raise PipelineError("held evidence path has an unsafe component")
    return selected


def read_bounded_relative(
    root: Path,
    parts: Iterable[str],
    *,
    max_bytes: int,
    label: str,
) -> tuple[Path, bytes]:
    """Read one plain root-relative file exactly once through its held parent."""

    selected = _safe_components(parts)
    if not Path(root).is_absolute() or type(max_bytes) is not int or max_bytes < 0:
        raise PipelineError(f"{label} read authority is invalid")
    try:
        with held_directory_guard(Path(root), selected[:-1]) as directory:
            name = selected[-1]
            expected = directory.entry_stat(name)
            if not stat.S_ISREG(expected.st_mode) or stat.S_ISLNK(expected.st_mode):
                raise PipelineError(f"{label} is not a plain file")
            if expected.st_size > max_bytes:
                raise PipelineError(f"{label} exceeds {max_bytes} bytes")
            with directory.binary_reader(name, expected, label=label) as handle:
                raw = handle.read(max_bytes + 1)
            if len(raw) > max_bytes:
                raise PipelineError(f"{label} exceeds {max_bytes} bytes")
            return directory.path / name, raw
    except ControllerError as exc:
        raise PipelineError(f"{label} cannot be read safely: {shown_error(exc)}") from exc


def scan_bounded_json_directory(
    root: Path,
    components: Iterable[str],
    *,
    required_hashes: Iterable[str],
    max_entries: int,
    max_bytes: int,
    max_total_bytes: int,
    label: str,
) -> tuple[
    dict[str, tuple[Path, bytes]],
    list[dict[str, str]],
    bool,
    int,
    bool,
]:
    """Stream held JSON children and retain only required exact-byte digests."""

    selected = _safe_components(components)
    required = frozenset(required_hashes)
    if not Path(root).is_absolute():
        raise PipelineError(f"{label} root authority is invalid")
    if type(max_entries) is not int or max_entries < 1:
        raise PipelineError(f"{label} enumeration bound is invalid")
    if type(max_bytes) is not int or max_bytes < 0:
        raise PipelineError(f"{label} read bound is invalid")
    if type(max_total_bytes) is not int or max_total_bytes < 0:
        raise PipelineError(f"{label} aggregate read bound is invalid")
    values: dict[str, tuple[Path, bytes]] = {}
    issues: list[dict[str, str]] = []
    consumed = 0
    aggregate_exhausted = False
    entered = False
    try:
        with held_directory_guard(Path(root), selected) as directory:
            entered = True
            names, truncated = directory.scan_names(max_entries)
            for name in sorted(names):
                if required.issubset(values):
                    break
                if not name.endswith(".json"):
                    continue
                path = directory.path / name
                try:
                    expected = directory.entry_stat(name)
                    if not stat.S_ISREG(expected.st_mode) or stat.S_ISLNK(expected.st_mode):
                        raise PipelineError(f"{label} is not a plain file")
                    if expected.st_size > max_bytes:
                        raise PipelineError(f"{label} exceeds {max_bytes} bytes")
                    remaining = max_total_bytes - consumed
                    if expected.st_size > remaining:
                        issues.append({
                            "path": str(path),
                            "error": word('runtime.reprose_engine.answer.aggregate_read_exceeds_bytes', label=label, max_total_bytes=max_total_bytes),
                        })
                        aggregate_exhausted = True
                        break
                    with directory.binary_reader(name, expected, label=label) as handle:
                        allowance = min(max_bytes + 1, remaining)
                        consumed += allowance
                        raw = handle.read(allowance)
                        consumed -= allowance - len(raw)
                    if len(raw) > max_bytes:
                        raise PipelineError(f"{label} exceeds {max_bytes} bytes")
                    digest = sha256(raw).hexdigest()
                    if digest in required:
                        values.setdefault(digest, (path, raw))
                except (ControllerError, OSError, PipelineError) as exc:
                    if getattr(exc, "cleanup_unproven", False):
                        raise
                    issues.append({"path": str(path), "error": shown_error(exc)})
    except FileNotFoundError as exc:
        if not entered:
            raise
        raise PipelineError(f"{label} directory scan failed after entry: {shown_error(exc)}") from exc
    return values, issues, truncated, consumed, aggregate_exhausted


def parse_patch_submission_bytes(raw: bytes, path: Path) -> PatchSubmission:
    """Parse the exact held attempt bytes without reopening their pathname."""

    value = _strict_json(raw, path)
    if not isinstance(value, Mapping) or set(value) != {"patches"}:
        raise PipelineError("patch submission must have exactly the top-level key 'patches'")
    patches = value["patches"]
    if not isinstance(patches, list):
        raise PipelineError("patches must be an ordered array")
    return PatchSubmission(
        raw_bytes=raw,
        raw_sha256=sha256(raw).hexdigest(),
        patches=tuple(patches),
    )


def _held_rejected(
    campaign: Campaign, directory_name: str, stack: ExitStack
) -> GuardedDirectory | None:
    guard = stack.enter_context(held_directory_guard(Path(campaign.root), ()))
    for component in (*_relative_report_components(campaign), directory_name):
        try:
            expected = guard.entry_stat(component)
        except FileNotFoundError:
            return None
        if not stat.S_ISDIR(expected.st_mode) or stat.S_ISLNK(expected.st_mode):
            raise PipelineError("retained rejection directory chain is not plain")
        guard = stack.enter_context(guard.subdirectory(component, expected))
    expected_path = Path(campaign.report_root) / directory_name
    if guard.path != expected_path:
        raise PipelineError("held retained rejection root changed containment")
    return guard


def read_record_values(
    campaign: Campaign, directory_name: str
) -> tuple[list[tuple[Path, Any]], list[dict[str, str]]]:
    """Return bounded strict-JSON values and every read issue."""

    values: list[tuple[Path, Any]] = []
    issues: list[dict[str, str]] = []
    try:
        with ExitStack() as stack:
            directory = _held_rejected(campaign, directory_name, stack)
            if directory is None:
                return values, issues
            names, truncated = directory.scan_names(MAX_DIRECTORY_ENTRIES)
            if truncated:
                issues.append({
                    "record_path": str(directory.path),
                    "error": (
                        word('runtime.reprose_engine.answer.retained_rejection_enumeration_exceeded', max_entries=MAX_DIRECTORY_ENTRIES)
                    ),
                })
            for name in sorted(names):
                if not name.endswith(".json"):
                    continue
                path = directory.path / name
                try:
                    expected = directory.entry_stat(name)
                    if not stat.S_ISREG(expected.st_mode) or stat.S_ISLNK(expected.st_mode):
                        raise PipelineError("retained rejection entry is not a plain file")
                    with directory.binary_reader(
                        name, expected, label=word('runtime.reprose_engine.answer.retained_rejection')
                    ) as handle:
                        raw = handle.read(MAX_RECORD_BYTES + 1)
                    if len(raw) > MAX_RECORD_BYTES:
                        raise PipelineError(
                            f"retained rejection exceeds {MAX_RECORD_BYTES} bytes"
                        )
                    values.append((path, _strict_json(raw, path)))
                except (ControllerError, OSError, PipelineError) as exc:
                    issues.append({"record_path": str(path), "error": shown_error(exc)})
    except (ControllerError, OSError, PipelineError) as exc:
        issues.append({
            "record_path": str(Path(campaign.report_root) / directory_name),
            "error": shown_error(exc),
        })
    return values, issues


__all__ = (
    "MAX_AGGREGATE_READ_BYTES",
    "MAX_DIRECTORY_ENTRIES",
    "MAX_RECORD_BYTES",
    "parse_patch_submission_bytes",
    "read_bounded_relative",
    "read_record_values",
    "scan_bounded_json_directory",
)
