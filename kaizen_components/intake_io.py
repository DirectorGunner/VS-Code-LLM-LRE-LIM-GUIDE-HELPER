"""Portable contained paths for structured intake stores and source references."""

from pathlib import Path, PureWindowsPath

from kaizen_components.manage.content_store_records import validate_portable_location
from .denials import KaizenDenied
from .paths import TOOL_ROOT
from .savmi.catalogue import word


def object_path(location: str, key: str | None = None, root: Path | None = None) -> Path:
    """A portable location, and a key beneath it, resolved beneath root, the tool root unless a caller names another."""
    parts = [validate_portable_location(location)]
    if key is not None:
        parts.append(validate_portable_location(key))
    for part in parts:
        invalid = any(char in part for char in ':<>"|?*') or PureWindowsPath(part).is_reserved()
        invalid = invalid or any(segment.endswith((".", " ")) for segment in part.split("/"))
        if invalid:
            raise KaizenDenied("DENIED_PATH_NOT_PORTABLE", {
                "path": part, "required_action": word("intake.source.path")}, exit_code=2)
    root = (TOOL_ROOT if root is None else root).resolve()
    target = root
    for part in parts:
        for segment in part.split("/"):
            target /= segment
            if target.is_symlink() or target.is_junction():
                raise KaizenDenied("DENIED_PATH_OUTSIDE_ROOT", {
                    "location": location, "required_action": word("intake.source.path")}, exit_code=2)
    target = target.resolve()
    if not target.is_relative_to(root):
        raise KaizenDenied("DENIED_PATH_OUTSIDE_ROOT", {
            "location": location, "required_action": word("intake.source.path")}, exit_code=2)
    return target
