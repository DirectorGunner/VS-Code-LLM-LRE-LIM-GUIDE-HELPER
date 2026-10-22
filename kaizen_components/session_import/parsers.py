"""Provider parser dispatch.

A parser reads exactly the bytes it is handed and returns a :class:`ParsedSession`. It never
mutates files, environment, database, clock, or runtime state, and it never refuses on an unknown
provider record kind: an unmapped kind is classified ``unclassified`` and reported as a finding, so
a provider adding a record type cannot cost a whole session.

Integrity still fails closed. The append-only prefix check, the source-set digest, and the secret
markers all refuse, because those protect an already-imported fact rather than describe a new one.
"""

from __future__ import annotations

from kaizen_components.language_text import word
from kaizen_components.message_display import text
from kaizen_components.denial_display import attach_denial

import json

from . import claude_code, codex
from .parsed import MAX_VALUE_BYTES, ParsedPart, ParsedRecord, ParsedSession, clean_text
from ..denials import KaizenDenied
from .admission import admit_source, validate_value

PARSER_VERSIONS = {"codex": "codex-jsonl-4", "claude": "claude-jsonl-4"}
PARSERS = {"codex": codex.parse, "claude": claude_code.parse}
PROVIDERS = ("claude", "codex")


def parse(provider: str, data: bytes, transcript_path: str = "") -> ParsedSession:
    """Parse one transcript for a known provider."""
    if provider not in PARSERS:
        raise KaizenDenied(
            "DENIED_IMPORT_PROVIDER_UNKNOWN",
            {"provider": provider, "allowed": sorted(PARSERS),
             "required_action": word('runtime.session_import.required_action.name_one_of', parsers=', '.join(sorted(PARSERS)))},
            exit_code=2,
        )
    admit_source(provider, data)
    session = _cleaned(PARSERS[provider](data, transcript_path))
    validate_value(session.native_session_id, "native_session_id")
    if any(ord(char) < 32 or ord(char) == 127 for char in session.native_session_id):
        raise attach_denial(KaizenDenied("DENIED_IMPORT_SESSION_IDENTITY_INVALID", {
            "required_action": (text('runtime.manage.session_intake.identity.controls')).canonical,
        }, exit_code=2), required_action=text('runtime.manage.session_intake.identity.controls'))
    return session


def _cleaned(session: ParsedSession) -> ParsedSession:
    """Normalize control characters out of every parsed column value.

    Part values are normalized where they are bounded. Column values are normalized here, one
    funnel for both parsers, so a stray control character in a title, a path, or a preserved
    message cannot cost the whole import at the write guard.
    """
    for values in (session.columns, *(record.columns for record in session.records)):
        for key, value in values.items():
            if isinstance(value, str):
                values[key] = clean_text(value)
    for group in session.children.values():
        for item in group:
            _clean_mapping(item)
    for record in session.records:
        for child in record.children.values():
            for item in (child if isinstance(child, list) else [child]):
                _clean_mapping(item)
    return session


def _clean_mapping(item: object) -> None:
    if not isinstance(item, dict):
        return
    for key, value in item.items():
        if isinstance(value, str):
            item[key] = clean_text(value)
        elif isinstance(value, list):
            for element in value:
                _clean_mapping(element)


def detect_provider(data: bytes) -> str | None:
    """Detect complete top-level envelopes within a bounded prefix; ignore nested content."""
    for raw in data[:65536].split(b"\n"):
        try:
            row = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            continue
        if not isinstance(row, dict):
            continue
        if row.get("type") == "session_meta" and isinstance(row.get("payload"), dict):
            return "codex"
        if "sessionId" in row or "parentUuid" in row:
            return "claude"
    return None


__all__ = ["MAX_VALUE_BYTES", "PARSERS", "PARSER_VERSIONS", "PROVIDERS", "ParsedPart",
           "ParsedRecord", "ParsedSession", "detect_provider", "parse"]
