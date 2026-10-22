"""Associate imported source metadata with an existing campaign, including restarts."""

from __future__ import annotations

import ntpath
import posixpath
from pathlib import Path

from ..denials import KaizenDenied
from ..paths import stored_path
from .campaign_groups import attach_session
from .group_schema import groups_present


def normalized_path(value):
    """The stored form of a transcript's working folder, the form a campaign root is stored in; None for a folder
    that is not an absolute path or lies under no named folder."""
    if not isinstance(value, str) or not value.strip():
        return None
    path = value.replace("\\", "/")
    if not (posixpath.isabs(path) or ntpath.isabs(path)):
        return None
    try:
        return stored_path(Path(path))
    except KaizenDenied:
        return None


def _holds(root, path):
    """Whether a stored campaign root holds a stored working folder; the tool root itself, stored as ".", holds every
    path written relative to it."""
    if root == ".":
        return not path.startswith("$")
    return path == root or path.startswith(root.rstrip("/") + "/")


def auto_attach(conn, imported, parsed):
    """Match only declared campaign directories; never inspect the engine or source folders."""
    if not groups_present(conn):
        return
    provider = imported["provider"]
    held = conn.execute(f"SELECT group_id FROM provider_session_member WHERE {provider}_session_id=?",
                        (imported["session_id"],)).fetchone()
    if held:
        attach_session(conn, held[0], imported)
        return
    raw = [parsed.columns.get("cwd")] if provider == "codex" else [
        record.columns.get("cwd") for record in parsed.records]
    paths = {normalized_path(value) for value in raw if value}
    if not paths or None in paths:
        return
    groups = conn.execute("SELECT id,campaign_path FROM provider_session_group").fetchall()
    selected = set()
    for path in paths:
        matches = [(len(root), identity) for identity, root in groups if _holds(root, path)]
        selected.add(max(matches)[1] if matches else None)
    if len(selected) == 1 and None not in selected:
        attach_session(conn, selected.pop(), imported)
    elif any(identity is not None for identity in selected):
        imported["campaign_grouping"] = {"status": "unassigned", "reason": "multiple_or_unmatched_source_directories"}
