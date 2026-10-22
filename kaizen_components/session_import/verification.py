"""The append-only prefix contract for an observed transcript.

A provider writes its transcript by appending. Kaizen stores how many bytes it has verified and the
SHA-256 of exactly that prefix, so a later read proves the file it already imported is still the
file it imported. A transcript that shrank, or whose verified bytes changed, is a conflict and is
refused. It is never silently re-verified, because that would let a rewritten history overwrite an
imported fact.

This holds no CLI surface and no database identity of its own. It reads a path and the two
prefix columns the provider session row carries.
"""

from __future__ import annotations

from kaizen_components.language_text import word
from kaizen_components.message_display import text
from kaizen_components.denial_display import attach_denial

import hashlib
from pathlib import Path
from typing import Any

from ..denials import KaizenDenied
from ..paths import shown_error


def prefix_sha256(data: bytes, length: int) -> str:
    """Hash exactly the first ``length`` bytes."""
    return hashlib.sha256(data[:length]).hexdigest()


def read_transcript(path_text: str) -> bytes:
    """Read a transcript whole, denying with a typed refusal when it is unreachable."""
    path = Path(path_text)
    if not path.is_absolute():
        raise KaizenDenied(
            "DENIED_TRANSCRIPT_PATH_RELATIVE",
            {"path": path_text,
             "required_action": word('runtime.session_import.required_action.name_transcript_absolute_path')},
            exit_code=2,
        )
    try:
        return path.read_bytes()
    except OSError as error:
        raise attach_denial(KaizenDenied(
            "DENIED_TRANSCRIPT_UNREADABLE",
            {"path": path_text, "detail": shown_error(error)[:160],
             "required_action": (text('runtime.manage.session_intake.transcript.unreadable')).canonical},
            exit_code=2,
        ), required_action=text('runtime.manage.session_intake.transcript.unreadable')) from error


def verify_growth(data: bytes, verified_bytes: int, verified_sha256: str,
                  native_session_id: str) -> dict[str, Any]:
    """Prove the stored prefix still holds, and report how far the file has grown past it.

    Returns the byte count that has not been imported yet. Refuses on a shrink and on a prefix
    whose hash no longer matches, both of which mean the transcript is not the append-only file
    Kaizen recorded.
    """
    observed = len(data)
    if observed < verified_bytes:
        raise attach_denial(KaizenDenied(
            "DENIED_TRANSCRIPT_SHRANK",
            {"native_session_id": native_session_id,
             "verified_prefix_bytes": verified_bytes, "observed_byte_length": observed,
             "required_action": (text('runtime.manage.session_intake.prefix.shrank')).canonical},
            exit_code=2,
        ), required_action=text('runtime.manage.session_intake.prefix.shrank'))
    actual = prefix_sha256(data, verified_bytes)
    if verified_bytes and actual != verified_sha256:
        raise attach_denial(KaizenDenied(
            "DENIED_TRANSCRIPT_PREFIX_CHANGED",
            {"native_session_id": native_session_id,
             "verified_prefix_bytes": verified_bytes,
             "expected_sha256": verified_sha256, "observed_sha256": actual,
             "required_action": (text('runtime.manage.session_intake.prefix.changed')).canonical},
            exit_code=2,
        ), required_action=text('runtime.manage.session_intake.prefix.changed'))
    return {
        "observed_byte_length": observed,
        "verified_prefix_bytes": verified_bytes,
        "grown_bytes": observed - verified_bytes,
        "drifted": observed > verified_bytes,
    }


def source_set_digest(provider: str, native_session_id: str, parser_version: str,
                      data: bytes) -> str:
    """Content fingerprint of one import's inputs, stored on the attempt row."""
    digest = hashlib.sha256()
    digest.update(f"{provider}|{native_session_id}|{parser_version}|{len(data)}|".encode("utf-8"))
    digest.update(hashlib.sha256(data).digest())
    return digest.hexdigest()


__all__ = ["prefix_sha256", "read_transcript", "source_set_digest", "verify_growth"]
