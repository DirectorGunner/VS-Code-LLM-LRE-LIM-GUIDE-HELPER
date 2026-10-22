"""Capture a strict specification manifest and the exact file bytes admitted by it."""

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import stat
from typing import Any

from .. import paths
from .text import deny


GENERATED = frozenset({"index.md", "provenance.json", "manifest.json", ".owner.json"})
SHA = re.compile(r"[0-9a-f]{64}\Z")


@dataclass(frozen=True)
class CapturedSpec:
    manifest: dict[str, Any]
    files: dict[str, bytes]


def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha(value: Any) -> str:
    if not isinstance(value, str) or SHA.fullmatch(value) is None:
        deny("invalid", field="sha256")
    return value


def text(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        deny("invalid", field=field)
    return value


def keys(value: Any, required: set[str], optional: set[str] | None = None) -> dict:
    if not isinstance(value, dict) or set(value) - required - (optional or set()) or required - set(value):
        deny("invalid", fields=sorted(required))
    return value


def _pairs(items):
    result = {}
    for key, value in items:
        if key in result:
            deny("invalid", duplicate_key=key)
        result[key] = value
    return result


def decode(data: bytes) -> Any:
    try:
        return json.loads(data.decode("utf-8"), object_pairs_hook=_pairs,
                          parse_constant=lambda value: deny("invalid", constant=value))
    except (ValueError, UnicodeError):
        deny("invalid", field="json")


def safe_path(root: Path, relative: str) -> Path:
    """Reject traversal and reparse components before resolving a managed or source file."""
    value = text(relative, "path")
    pure = PurePosixPath(value)
    if (pure.is_absolute() or "\\" in value or ":" in value or pure.as_posix() != value
            or any(part in (".", "..") or part.endswith((" ", ".")) for part in pure.parts)
            or any(char in value for char in '<>"|?*\x00\r\n')):
        deny("invalid", path=value)
    target = root
    for part in pure.parts:
        target = target / part
        if target.exists() or target.is_symlink():
            info = target.lstat()
            if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                deny("invalid", path=value)
    if not target.resolve().is_relative_to(root.resolve()):
        deny("invalid", path=value)
    return target


def _file(root: Path, item: dict, files: dict[str, bytes], used: set[str]) -> None:
    name = text(item["path"], "path")
    folded = name.casefold()
    if folded in used or any(part.casefold() in GENERATED for part in PurePosixPath(name).parts):
        deny("invalid", path=name)
    target = safe_path(root, name)
    try:
        data = target.read_bytes()
        data.decode("utf-8")
    except (OSError, UnicodeError):
        deny("invalid", path=name)
    if not data.strip() or digest(data) != sha(item["sha256"]):
        deny("invalid", path=name, expected=item["sha256"], actual=digest(data))
    used.add(folded)
    files[name] = data


def capture_manifest(raw_path: Any) -> CapturedSpec:
    """Read once; later installation receives these bytes rather than reopening source files."""
    candidate = paths.resolve_declared_path(text(raw_path, "design_spec_path"))
    root = paths.WORK_ROOT.resolve()
    if not candidate.resolve().is_relative_to(root):
        deny("invalid", path=candidate)
    candidate = safe_path(root, candidate.relative_to(root).as_posix())
    try:
        manifest = decode(candidate.read_bytes())
    except OSError:
        deny("invalid", path=candidate)
    keys(manifest, {"format", "core", "sections", "sources", "coverage"})
    if type(manifest["format"]) is not int or manifest["format"] != 1:
        deny("invalid", field="format")
    keys(manifest["core"], {"path", "sha256"})
    for field in ("sections", "sources", "coverage"):
        if not isinstance(manifest[field], list):
            deny("invalid", field=field)
    files, used, section_keys = {}, set(), {"core"}
    _file(candidate.parent, manifest["core"], files, used)
    for section in manifest["sections"]:
        keys(section, {"key", "path", "sha256", "covers", "load_when"})
        key = text(section["key"], "key")
        if re.fullmatch(r"[a-z][a-z0-9_-]*", key) is None or key in section_keys:
            deny("invalid", field="key", key=key)
        section_keys.add(key)
        text(section["covers"], "covers")
        trigger = text(section["load_when"], "load_when")
        if any(char in section["covers"] + trigger for char in "\r\n"):
            deny("invalid", field="routing")
        if trigger.strip().casefold() in ("read if needed", "if needed", "when needed"):
            deny("invalid", field="load_when")
        _file(candidate.parent, section, files, used)
    _sources_and_coverage(manifest, section_keys)
    return CapturedSpec(manifest, files)


def _sources_and_coverage(manifest: dict, section_keys: set[str]) -> None:
    sources, bindings = set(), set()
    for source in manifest["sources"]:
        keys(source, {"id", "content_hash", "record_id", "revision_id", "role"})
        for field in ("id", "record_id", "revision_id"):
            text(source[field], field)
        sha(source["content_hash"])
        if source["id"] in sources or source["role"] not in ("binding", "supporting"):
            deny("invalid", field="sources")
        sources.add(source["id"])
        if source["role"] == "binding":
            bindings.add(source["id"])
    covered, requirements = set(), set()
    for entry in manifest["coverage"]:
        keys(entry, {"source_id", "requirement", "targets"})
        text(entry["source_id"], "source_id")
        requirement = text(entry["requirement"], "requirement")
        targets = entry["targets"]
        if (entry["source_id"] not in sources or not isinstance(targets, list) or not targets
                or not all(isinstance(target, str) and target in section_keys for target in targets)
                or len(set(targets)) != len(targets)):
            deny("invalid", field="coverage")
        identity = (entry["source_id"], requirement)
        if identity in requirements:
            deny("invalid", field="coverage")
        requirements.add(identity)
        covered.add(entry["source_id"])
    if not bindings or bindings - covered:
        deny("invalid", field="coverage", uncovered=sorted(bindings - covered))
