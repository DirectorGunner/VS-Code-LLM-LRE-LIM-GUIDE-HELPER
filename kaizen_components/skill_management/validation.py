"""Stdlib-only skill package records: each package's metadata and hashes.

A package fails only when its directory or a readable SKILL.md is absent. Its content is not validated, and
discovery classifies each skill's folder links per host."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import textwrap
from typing import Any

from kaizen_components.paths import shown_error
from .core import SCHEMA_VERSION, is_directory_link, path_text, resolved, sha256_file

_SKIP_DIRS = {".git", "__pycache__", "node_modules"}

def _strip_scalar(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        if value[0] == "'":
            return value[1:-1].replace("''", "'")
        try:
            return json.loads(value)
        except ValueError:
            pass
        return value[1:-1]
    return value
def parse_frontmatter(text: str) -> tuple[dict[str, Any], list[str]]:
    """Parse the small YAML subset used by skill frontmatter."""
    errors: list[str] = []
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, ["SKILL.md must start with YAML frontmatter (`---`)"]
    try:
        end = next(i for i in range(1, len(lines)) if lines[i].strip() == "---")
    except StopIteration:
        return {}, ["SKILL.md frontmatter has no closing `---`"]
    body = lines[1:end]
    data: dict[str, Any] = {}
    i = 0
    while i < len(body):
        line = body[i]
        if not line.strip() or line.lstrip().startswith("#"):
            i += 1
            continue
        if line[:1].isspace() or ":" not in line:
            errors.append(f"unsupported frontmatter line {i + 2}: {line.strip()}")
            i += 1
            continue
        key, raw = line.split(":", 1)
        key = key.strip()
        raw = raw.strip()
        if key in data:
            errors.append(f"duplicate frontmatter key: {key}")
        if key == "metadata" and not raw:
            nested: list[str] = []
            i += 1
            while i < len(body) and (not body[i].strip() or body[i][:1].isspace()):
                nested.append(body[i])
                i += 1
            fields, nested_errors = parse_frontmatter("---\n" + textwrap.dedent("\n".join(nested)) + "\n---")
            data[key] = fields
            errors.extend(f"metadata: {error}" for error in nested_errors)
            if any(not isinstance(value, str) for value in fields.values()):
                errors.append("metadata values must be strings")
            continue
        if raw in (">", ">-", "|", "|-"):
            parts: list[str] = []
            i += 1
            while i < len(body) and (not body[i].strip() or body[i][:1].isspace()):
                parts.append(body[i].strip())
                i += 1
            data[key] = ("\n" if raw.startswith("|") else " ").join(parts).strip()
            continue
        if not raw:
            values: list[str] = []
            i += 1
            while i < len(body) and (not body[i].strip() or body[i][:1].isspace()):
                item = body[i].strip()
                if item.startswith("- "):
                    values.append(_strip_scalar(item[2:]))
                elif item:
                    errors.append(f"unsupported nested frontmatter at line {i + 2}: {item}")
                i += 1
            data[key] = values
            continue
        if raw.startswith("[") and raw.endswith("]"):
            data[key] = [_strip_scalar(item) for item in raw[1:-1].split(",") if item.strip()]
        else:
            data[key] = _strip_scalar(raw)
        i += 1
    return data, errors

def _iter_package_files(root: Path):
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        kept: list[str] = []
        current = Path(dirpath)
        for dirname in sorted(d for d in dirnames if d not in _SKIP_DIRS):
            candidate = current / dirname
            if is_directory_link(candidate):
                yield candidate
            else:
                kept.append(dirname)
        dirnames[:] = kept
        for filename in sorted(filenames):
            yield current / filename
def package_sha256(root: str | os.PathLike[str]) -> str:
    """Hash package-relative paths and bytes without following directory links."""
    root = resolved(root)
    digest = hashlib.sha256()
    for path in _iter_package_files(root):
        try:
            rel = path.relative_to(root).as_posix().encode("utf-8")
            digest.update(rel)
            digest.update(b"\0")
            if path.is_symlink() or is_directory_link(path):
                try:
                    target = os.readlink(path)
                except OSError:
                    target = os.path.realpath(path)
                digest.update(b"link\0")
                digest.update(str(target).encode("utf-8"))
            else:
                digest.update(path.read_bytes())
            digest.update(b"\0")
        except OSError:
            digest.update(b"<unreadable>\0")
    return digest.hexdigest()
def _empty_record(root: Path, errors: list[str]) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "path": path_text(root),
        "name": root.name,
        "display_name": root.name,
        "description": "",
        "valid": False,
        "errors": sorted(set(errors)),
        "warnings": [],
        "skill_md_path": path_text(root / "SKILL.md"),
        "skill_md_sha256": "",
        "package_sha256": package_sha256(root) if root.is_dir() else "",
    }
def validate_skill_package(skill_dir: str | os.PathLike[str]) -> dict[str, Any]:
    """Return one skill package's metadata and hashes, failing only a package with no readable SKILL.md."""
    root = resolved(skill_dir)
    skill_md = root / "SKILL.md"
    if not root.is_dir():
        return _empty_record(root, ["skill package directory does not exist"])
    if not skill_md.is_file():
        return _empty_record(root, ["missing SKILL.md"])
    try:
        metadata, _ = parse_frontmatter(skill_md.read_text(encoding="utf-8"))
    except UnicodeDecodeError:
        metadata = {}
    except OSError as exc:
        return _empty_record(root, [f"cannot read SKILL.md: {type(exc).__name__}: {shown_error(exc)}"])
    name = metadata.get("name")
    name = name if isinstance(name, str) and name else root.name
    description = metadata.get("description")
    return {
        "schema_version": SCHEMA_VERSION,
        "path": path_text(root),
        "name": name,
        "display_name": name,
        "description": description if isinstance(description, str) else "",
        "valid": True,
        "errors": [],
        "warnings": [],
        "skill_md_path": path_text(skill_md),
        "skill_md_sha256": sha256_file(skill_md),
        "package_sha256": package_sha256(root),
    }
