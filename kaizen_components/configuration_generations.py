"""The configuration key space and the config_settings generations recorded from configuration.toml."""

from __future__ import annotations

import hashlib
from typing import Any

from .hashing import utc_text_hash


def flatten_configuration(parsed: dict[str, Any]) -> list[tuple[str, Any]]:
    """Flatten parsed configuration.toml into (dotted semantic key, scalar value) pairs.

    This IS the configuration key space: `config_settings.semantic_key` holds these keys and every
    reader resolves against them. Every consumer must flatten through this one function: a second
    flatten is how two consumers end up on different keys for the same setting.
    """

    from kaizen_components.message_display import capture, exception

    flattened: list[tuple[str, Any]] = []

    def visit(prefix: str, value: Any) -> None:
        if isinstance(value, dict):
            for key in sorted(value):
                if not isinstance(key, str) or not key:
                    raise exception(RuntimeError, "runtime.savmi.configuration.invalid_key")
                visit(f"{prefix}.{key}" if prefix else key, value[key])
            return
        if isinstance(value, (list, tuple, bytes, bytearray)) or value is None:
            raise exception(RuntimeError, "runtime.savmi.configuration.unsupported_scalar", prefix=capture(prefix))
        if type(value) not in (bool, int, float, str):
            raise exception(RuntimeError, "runtime.savmi.configuration.unsupported_type", prefix=capture(prefix))
        flattened.append((prefix, value))

    visit("", parsed)
    return flattened


def sync_config_settings(
    conn: Any, synced_at: str, *, source_command: str | None = None
) -> int:
    """Append one complete generation of the declared values, unless the file already has one.

    Consumers read configuration.toml directly, so this records rather than serves: each generation
    says what the file held at one moment, and prior generations stay readable so an operator can
    see what they were running before an edit. A file whose bytes already carry a receipt appends
    nothing, which keeps the history a record of changes instead of a record of commands.

    The bytes come from the one reader rather than from a second open, so the generation recorded
    here is guaranteed to describe the bytes the rest of the process is acting on.
    """

    from .configuration_settings import document

    read = document()
    if not read.raw:
        return 0
    raw = read.raw
    flattened = list(read.values.items())
    source_hash = hashlib.sha256(raw).hexdigest()
    projected: list[tuple[Any, ...]] = []
    for semantic_key, value in flattened:
        if type(value) is bool:
            value_type, columns = "boolean", (None, None, None, int(value))
        elif type(value) is int:
            value_type, columns = "integer", (value, None, None, None)
        elif type(value) is float:
            value_type, columns = "real", (None, value, None, None)
        else:
            value_type, columns = "text", (None, None, value, None)
        content_hash = utc_text_hash(
            {
                "semantic_key": semantic_key,
                "value_type": value_type,
                "value": value,
                "source_document": "configuration.toml",
                "source_sha256": source_hash,
            }
        )
        projected.append(
            (
                semantic_key,
                value_type,
                *columns,
                "configuration.toml",
                source_hash,
                content_hash,
            )
        )

    recorded = conn.execute(
        "SELECT id FROM config_sync WHERE source_sha256=? LIMIT 1", (source_hash,)
    ).fetchone()
    if recorded is not None:
        return len(projected)

    # Lazily, so reading configuration never loads the database lifecycle modules.
    from .database_lifecycle.schema_connections import new_id

    sync_id = new_id("cfs")
    conn.execute(
        "INSERT INTO config_sync (id, created_at, source_document, source_sha256, setting_count,"
        " source_command) VALUES (?,?,'configuration.toml',?,?,?)",
        (sync_id, synced_at, source_hash, len(projected), source_command),
    )
    for row in projected:
        conn.execute(
            "INSERT INTO config_settings "
            "(sync_id,semantic_key,value_type,integer_value,real_value,text_value,boolean_value,"
            "source_document,source_sha256,synced_at,content_hash) "
            "VALUES (?,?,?,?,?,?,?,'configuration.toml',?,?,?)",
            (sync_id, *row[:6], row[7], synced_at, row[8]),
        )
    return len(flattened)
