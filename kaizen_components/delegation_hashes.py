"""Canonical integrity for the complete persisted delegation content."""

from __future__ import annotations

from typing import Any, Mapping

from .hashing import utc_text_hash


PACKET_FIELDS = (
    "id", "created_at", "packet_type", "target_id", "request_id", "title", "summary", "body", "payload_json",
)


def packet_hash(row: Mapping[str, Any]) -> str:
    """Hash exact stored content, including null links and the unmodified payload string."""
    return utc_text_hash({field: row[field] for field in PACKET_FIELDS})
