"""Campaign configuration files and folders: the pipeline error, JSON and hash reads, canonical bytes, the working and report roots, containment and plain file checks, configured file and directory resolution, and the shown form of a location and of a file error."""

from __future__ import annotations

from kaizen_components.message_display import Message, capture, exception as display_exception

from ... import paths
from .. import serialization

import json
import os
import stat
from pathlib import Path
from typing import Any, NoReturn


class PipelineError(RuntimeError):
    """Raised when configured evidence cannot be trusted or processed."""


def _duplicate_rejecting_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    value: dict[str, Any] = {}
    for key, item in pairs:
        if key in value:
            raise display_exception(ValueError, 'campaign.validation.json.duplicate_key', json_key=capture(key))
        value[key] = item
    return value


def _reject_constant(value: str) -> NoReturn:
    raise display_exception(ValueError, 'campaign.validation.json.nonfinite', value=capture(value))


def _load_json(path: Path) -> Any:
    try:
        raw = path.read_bytes()
        text = raw.decode("utf-8", errors="strict")
        return json.loads(
            text,
            object_pairs_hook=_duplicate_rejecting_object,
            parse_constant=_reject_constant,
        )
    except (OSError, UnicodeError, ValueError, json.JSONDecodeError) as exc:
        raise display_exception(PipelineError, 'campaign.validation.json.unreadable', path=capture(path), error=capture(exc)) from exc


def _canonical_bytes(value: Any, *, newline: bool = False) -> bytes:
    """Return campaign-report bytes: compact, key-sorted, authored text kept as UTF-8."""

    return serialization.canonical_bytes(value, ascii_only=False, newline=newline)


def _sha256_file(path: Path) -> str:
    """Return a file's SHA-256, reporting an unreadable file as a pipeline failure."""

    try:
        return serialization.file_digest(path)
    except OSError as exc:
        raise display_exception(PipelineError, 'campaign.validation.hash.unreadable', path=capture(path), error=capture(exc)) from exc


# One spelling of the campaign layout. A reader that hand-copies these drifts from the loader and places files
# outside the working root they belong to.
DEFAULT_WORKING_ROOT = "working"
REPORTS_DIRECTORY = "reports"
DEFAULT_REPORT_ROOT = f"{DEFAULT_WORKING_ROOT}/{REPORTS_DIRECTORY}"


def _is_within(path: Path, root: Path) -> bool:
    def comparable(value: Path) -> Path:
        text = str(value)
        if os.name == "nt":
            if text.startswith("\\\\?\\UNC\\"):
                text = "\\\\" + text[8:]
            elif text.startswith("\\\\?\\"):
                text = text[4:]
        return Path(os.path.normcase(text))

    try:
        comparable(path).relative_to(comparable(root))
    except ValueError:
        return False
    return True


def _plain_file(path: Path, *, label: str | Message) -> Path:
    try:
        original_info = os.lstat(path)
        original_reparse = bool(
            stat.S_ISLNK(original_info.st_mode)
            or getattr(original_info, "st_file_attributes", 0)
            & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
        )
        if original_reparse or not stat.S_ISREG(original_info.st_mode):
            raise display_exception(
                PipelineError,
                'campaign.validation.path.plain_file',
                label=capture(label),
                path=capture(shown_location(path)),
            )
        resolved = path.resolve(strict=True)
        info = os.lstat(resolved)
    except PipelineError:
        raise
    except OSError as exc:
        raise display_exception(
            PipelineError,
            'campaign.validation.path.unavailable',
            label=capture(label),
            path=capture(shown_location(path)),
            reason=capture(error_reason(exc)),
        ) from exc
    reparse = bool(
        stat.S_ISLNK(info.st_mode)
        or getattr(info, "st_file_attributes", 0)
        & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    )
    if reparse or not stat.S_ISREG(info.st_mode):
        raise display_exception(
            PipelineError,
            'campaign.validation.path.plain_file',
            label=capture(label),
            path=capture(shown_location(resolved)),
        )
    return resolved


def _configured_file(root: Path, raw_path: Any, *, label: str | Message) -> Path:
    if type(raw_path) is not str or not raw_path:
        raise display_exception(PipelineError, 'campaign.validation.path.nonempty', label=capture(label))
    path = Path(raw_path)
    if not path.is_absolute():
        path = root / path
    return _plain_file(path, label=label)


def _configured_directory(root: Path, raw_path: Any, *, label: str | Message) -> Path:
    if type(raw_path) is not str or not raw_path:
        raise display_exception(PipelineError, 'campaign.validation.path.nonempty', label=capture(label))
    path = Path(raw_path)
    if not path.is_absolute():
        path = root / path
    return _existing_directory(path, label=label)


def _existing_directory(path: Path, *, label: str | Message) -> Path:
    try:
        resolved = path.resolve(strict=True)
    except OSError as exc:
        raise display_exception(
            PipelineError,
            'campaign.validation.path.unavailable',
            label=capture(label),
            path=capture(shown_location(path)),
            reason=capture(error_reason(exc)),
        ) from exc
    if not resolved.is_dir():
        raise display_exception(
            PipelineError,
            'campaign.validation.path.directory',
            label=capture(label),
            path=capture(shown_location(resolved)),
        )
    return resolved


def shown_location(location: str | os.PathLike[str]) -> str:
    """The form a campaign refusal shows a location in, which is never absolute.

    Inside the tool root it is paths.shown_path's tool-root-relative form. Inside a project data root that lies outside
    the tool root it is the data root's folder name and the path below it, such as
    Kaizen_<project folder name>/generation/reprose/campaigns. Anywhere else, and when it cannot be resolved, it is the
    bare name.
    """

    try:
        resolved, data_root = Path(location).resolve(strict=False), paths.DATA_ROOT.resolve(strict=False)
    except (OSError, RuntimeError, ValueError):
        return Path(location).name
    if not paths.path_in_root(paths.TOOL_ROOT, resolved) and paths.path_in_root(data_root, resolved):
        below = resolved.relative_to(data_root).as_posix()
        return data_root.name if below == "." else f"{data_root.name}/{below}"
    return paths.shown_path(resolved)


def error_reason(exc: Exception) -> str:
    """The reason a campaign refusal shows for a failed file operation: an operating system error's message without
    the absolute file name its own text spells, else the error's type name."""

    return getattr(exc, "strerror", None) or type(exc).__name__
