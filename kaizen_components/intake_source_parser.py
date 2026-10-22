"""Parse contained YouTube transcript and frame assets into immutable source units."""

from __future__ import annotations

from decimal import Decimal, localcontext
import hashlib
import json
from pathlib import Path, PureWindowsPath
import re
import stat
from urllib.parse import parse_qs, urlsplit
from typing import Literal, NoReturn, overload

from .denials import KaizenDenied
from .hashing import utc_text_hash
from .paths import DATA_ROOT, YT_TRANSCRIPTS_ROOT, shown_path
from .savmi.catalogue import word


TRANSCRIPT_CORPUS = YT_TRANSCRIPTS_ROOT.relative_to(DATA_ROOT)


def _deny(reason: str, **facts) -> NoReturn:
    raise KaizenDenied(f"DENIED_INTAKE_SOURCE_{reason.upper()}",
                       {**facts, "required_action": word(f"intake.source.{reason}")}, exit_code=2)


def package_hash(package: dict) -> str:
    """Hash the canonical package body without its own identity field."""
    return utc_text_hash({key: value for key, value in package.items() if key != "package_sha256"})


@overload
def _text(value: object, field: str, *, optional: Literal[False] = False) -> str: ...
@overload
def _text(value: object, field: str, *, optional: bool) -> str | None: ...
def _text(value: object, field: str, *, optional: bool = False) -> str | None:
    if optional and value is None:
        return None
    if not isinstance(value, str) or (not optional and not value):
        _deny("invalid", field=field)
    value.encode("utf-8")
    return value


def _number(value, field: str, *, positive=False) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (Decimal, int)):
        _deny("invalid", field=field)
    result = Decimal(value)
    if not result.is_finite() or result < 0 or (positive and not result):
        _deny("invalid", field=field)
    return result


def _end(start: Decimal, duration: Decimal) -> str:
    # _number admits only finite values, whose exponents are integers.
    start_exponent, duration_exponent = start.as_tuple().exponent, duration.as_tuple().exponent
    assert isinstance(start_exponent, int) and isinstance(duration_exponent, int)
    with localcontext() as context:
        context.prec = max(start.adjusted(), duration.adjusted()) - min(start_exponent, duration_exponent) + 2
        return format(start + duration, "f")


def _path(value: object, base: Path, boundary: Path, *, relative=False) -> Path:
    value = _text(value, "path")
    portable = value.replace("\\", "/")
    windows = PureWindowsPath(value)
    if ".." in portable.split("/") or (relative and (windows.drive or windows.root or portable.startswith("/"))):
        _deny("path", path=value)
    target = Path(value)
    target = target if target.is_absolute() else base / target
    root = DATA_ROOT.resolve()
    try:
        parts = target.relative_to(root).parts
    except ValueError:
        _deny("path", path=value)
    ancestor = root
    for part in parts:
        ancestor = ancestor / part
        metadata = ancestor.lstat()
        if stat.S_ISLNK(metadata.st_mode) or getattr(metadata, "st_file_attributes", 0) & 0x400:
            _deny("path", path=value)
    resolved = target.resolve(strict=True)
    if not resolved.is_relative_to(boundary.resolve()) or not resolved.is_file():
        _deny("path", path=value)
    return resolved


def _asset(path: Path, kind: str) -> tuple[dict, bytes]:
    raw = path.read_bytes()
    return {"kind": kind, "path": path.relative_to(DATA_ROOT.resolve()).as_posix(),
            "sha256": hashlib.sha256(raw).hexdigest(), "byte_count": len(raw)}, raw


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            _deny("invalid", field=key)
        result[key] = value
    return result


def _json(raw: bytes) -> dict:
    result = json.loads(raw.decode("utf-8-sig"), parse_float=Decimal,
                        parse_constant=Decimal, object_pairs_hook=_pairs)
    if not isinstance(result, dict):
        _deny("invalid", field="document")
    return result


def _video_url(value, video_id: str, field: str) -> str:
    value = _text(value, field)
    url = urlsplit(value)
    if url.scheme not in {"https", "http"} or url.username or url.password:
        _deny("invalid", field=field)
    if url.hostname == "youtu.be":
        matched = url.path.strip("/") == video_id
    elif url.hostname in {"youtube.com", "www.youtube.com", "m.youtube.com"}:
        matched = ((url.path == "/watch" and parse_qs(url.query).get("v") == [video_id])
                   or url.path in {f"/embed/{video_id}", f"/shorts/{video_id}"})
    else:
        matched = False
    if not matched:
        _deny("invalid", field=field)
    return value


def _units(document: dict, asset: dict) -> list[dict]:
    snippets = document.get("snippets")
    count = document.get("snippet_count")
    if not isinstance(snippets, list) or not snippets or type(count) is not int or count != len(snippets):
        _deny("invalid", field="snippet_count")
    result = []
    for index, snippet in enumerate(snippets):
        pointer = f"/snippets/{index}"
        if not isinstance(snippet, dict) or not isinstance(snippet.get("text"), str):
            _deny("invalid", field=pointer + "/text")
        text = snippet["text"]
        start = _number(snippet.get("start"), pointer + "/start")
        duration = _number(snippet.get("duration"), pointer + "/duration", positive=True)
        result.append({"unit_key": f"caption/{index}", "kind": "caption",
                       "source_pointer": asset["path"] + "#" + pointer,
                       "text": text, "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
                       "start_seconds": format(start, "f"), "duration_seconds": format(duration, "f"),
                       "end_seconds": _end(start, duration), "asset_path": asset["path"],
                       "asset_sha256": asset["sha256"], "time_basis": "declared_caption"})
    return result


def _frames(path: Path, bundle: Path, video_id: str) -> tuple[list[dict], list[dict]]:
    manifest_asset, raw = _asset(path, "frame_manifest")
    document = _json(raw)
    _video_url(document.get("source_url"), video_id, "source_url")
    frames, count = document.get("frames"), document.get("frame_count")
    if not isinstance(frames, list) or type(count) is not int or count != len(frames):
        _deny("invalid", field="frame_count")
    assets, units, indexes, paths = [manifest_asset], [], set(), set()
    for offset, frame in enumerate(frames):
        pointer = f"/frames/{offset}"
        if not isinstance(frame, dict):
            _deny("invalid", field=pointer)
        index = frame.get("index")
        if type(index) is not int or index < 0 or index in indexes:
            _deny("invalid", field=pointer + "/index")
        indexes.add(index)
        image = _path(frame.get("frame_file"), path.parent, bundle, relative=True)
        if image in paths or image.suffix.lower() not in {".png", ".jpg", ".jpeg"}:
            _deny("invalid", field=pointer + "/frame_file")
        paths.add(image)
        asset, raw = _asset(image, "frame")
        signature = b"\x89PNG\r\n\x1a\n" if image.suffix.lower() == ".png" else b"\xff\xd8\xff"
        if not raw.startswith(signature):
            _deny("invalid", field=pointer + "/frame_file")
        seconds = _number(frame.get("seconds"), pointer + "/seconds")
        unit = {"unit_key": f"frame/{index}", "kind": "frame",
                "source_pointer": manifest_asset["path"] + "#" + pointer,
                "text": None, "text_sha256": None, "start_seconds": format(seconds, "f"),
                "duration_seconds": None, "end_seconds": None, "asset_path": asset["path"],
                "asset_sha256": asset["sha256"], "time_basis": "declared_capture"}
        for field in ("label", "note"):
            if field in frame:
                unit[field] = _text(frame[field], pointer + "/" + field, optional=True)
        assets.append(asset)
        units.append(unit)
    return assets, units


def _load(path: str, frame_manifest_path: str | None) -> dict:
    root = DATA_ROOT.resolve()
    corpus = root / TRANSCRIPT_CORPUS
    transcript = _path(path, root, corpus)
    relative = transcript.relative_to(corpus).parts
    if len(relative) != 3:
        _deny("path", path=path)
    bundle = transcript.parent
    asset, raw = _asset(transcript, "transcript")
    source = _json(raw)
    video_id = _text(source.get("video_id"), "video_id")
    if not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
        _deny("invalid", field="video_id")
    video_url = _video_url(source.get("video_url"), video_id, "video_url")
    track = source.get("source")
    if track not in ("manual", "generated") or type(source.get("is_generated")) is not bool:
        _deny("invalid", field="source")
    if source["is_generated"] != (track == "generated"):
        _deny("invalid", field="is_generated")
    language = _text(source.get("language_code"), "language_code")
    if not re.fullmatch(r"[A-Za-z0-9_-]+", language):
        _deny("invalid", field="language_code")
    units, assets = _units(source, asset), [asset]
    package = {"adapter": "youtube-v1", "source_key": f"youtube/{video_id}/{track}/{language}",
               "video_id": video_id, "video_url": video_url, "track": track, "language": language,
               "title": _text(source.get("title"), "title", optional=True),
               "channel": _text(source.get("channel"), "channel", optional=True),
               "transcript_path": asset["path"], "transcript_sha256": asset["sha256"],
               "transcript_bytes": asset["byte_count"], "frame_manifest_path": None,
               "frame_manifest_sha256": None, "assets": assets, "units": units}
    if frame_manifest_path is not None:
        manifest = _path(frame_manifest_path, root, bundle)
        frame_assets, frame_units = _frames(manifest, bundle, video_id)
        package.update(frame_manifest_path=frame_assets[0]["path"], frame_manifest_sha256=frame_assets[0]["sha256"])
        assets.extend(frame_assets)
        units.extend(frame_units)
    for unit in units:
        unit["unit_hash"] = utc_text_hash(unit)
    for item in assets:
        candidate = _path(item["path"], root, bundle)
        checked, _ = _asset(candidate, item["kind"])
        if checked != item:
            _deny("changed", path=item["path"])
    package["package_sha256"] = package_hash(package)
    return package


def load_package(path: str, frame_manifest_path: str | None = None) -> dict:
    """Read original assets; reject invalid input with typed denials and never mutate source files."""
    try:
        return _load(path, frame_manifest_path)
    except KaizenDenied:
        raise
    except OSError as error:
        # The refusal shows the file that failed as every denial does: an input names it relative to the data root.
        failed = Path(str(error.filename or path))
        _deny("read", path=shown_path(failed if failed.is_absolute() else DATA_ROOT.resolve() / failed),
              error_type=type(error).__name__)
    except (ValueError, UnicodeError, ArithmeticError, TypeError, RecursionError) as error:
        _deny("invalid", error_type=type(error).__name__)
