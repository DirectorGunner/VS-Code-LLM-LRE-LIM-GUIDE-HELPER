"""Durable profile registry: the named identities every session is recorded under.

A profile row is an immutable id with a user-editable name. The built-in default profile
exists from installation; a session records the profile id it ran under (the default when
none is selected), and renaming a profile changes only the displayed name, never which
profile any session was recorded under.
"""

from __future__ import annotations

import hashlib
from typing import Any

PROFILE_DDL = [
    """
    CREATE TABLE IF NOT EXISTS profile (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL CHECK (length(trim(name)) > 0),
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        content_hash TEXT NOT NULL
    )
    """,
]
PROFILE_TABLES: tuple[str, ...] = ("profile",)
DEFAULT_PROFILE_ID = "default"


def _row_hash(profile_id: str, name: str) -> str:
    return hashlib.sha256(f"id={profile_id}\nname={name}".encode("utf-8")).hexdigest()


def seed_default_profile(conn: Any, now: str) -> None:
    """Idempotently insert the built-in default profile on an open control-DB connection."""
    conn.execute(
        "INSERT OR IGNORE INTO profile (id, name, created_at, updated_at, content_hash) "
        "VALUES (?, ?, ?, ?, ?)",
        (DEFAULT_PROFILE_ID, "Default", now, now, _row_hash(DEFAULT_PROFILE_ID, "Default")),
    )
