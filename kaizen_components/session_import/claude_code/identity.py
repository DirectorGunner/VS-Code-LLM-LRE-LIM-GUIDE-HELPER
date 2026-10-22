"""Stable identities and explicit parent relationships for Claude transcript sources."""

from __future__ import annotations

import hashlib
import ntpath
import posixpath


def transcript_identity(path: str, sessions: set[str], agents: set[str],
                        journal: bool, payload_agent: bool = False,
                        ambiguous_agent: bool = False) -> tuple[str, str | None, str | None]:
    """Resolve complete record evidence without a filename-only provisional session."""
    normalized = posixpath.normpath(path.replace("\\", "/")) if path else ""
    parts = normalized.split("/")
    name = parts[-1]
    if journal:
        if not path or not (posixpath.isabs(normalized) or ntpath.isabs(path)):
            return "", None, None
        if len(parts) >= 5 and parts[-4:-2] == ["subagents", "workflows"]:
            parent, run = parts[-5], parts[-2]
            return f"{parent}/workflow/{run}", parent, None
        if ntpath.splitdrive(path)[0]:
            normalized = normalized.casefold()
        digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
        return f"journal/{digest}", None, None
    if len(sessions) != 1:
        return "", None, None
    parent = next(iter(sessions))
    if name == f"{parent}.jsonl":
        return parent, None, None
    if name.startswith("agent-") or payload_agent:
        if len(agents) != 1:
            return "", None, None
        agent = next(iter(agents))
        return f"{parent}/agent/{agent}", parent, agent
    if ambiguous_agent:
        return "", None, None
    return parent, None, None


__all__ = ["transcript_identity"]
