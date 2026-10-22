"""Schema status and the write admission gate of the control database."""

from __future__ import annotations

from typing import Any

from kaizen_components import message_display as display
from kaizen_components.denial_display import attach_denial
from kaizen_components.language_text import command, word

from ..db_support import DB_PATH, KaizenDenied, MIGRATION_ID, SCHEMA_VERSION, schema_manifest, utc_text_hash
from ..paths import shown_error, shown_path
from . import schema_difference
from .schema_connections import now


def schema_status() -> dict[str, Any]:
    """Read-only schema status dict: version/migration/manifest flags + schema_ok/manifest_match gating; no writes."""
    from kaizen_components.database_lifecycle.queries_and_integrity import read_retry

    exists = DB_PATH.exists()
    if not exists:
        return {
            "db_path": shown_path(DB_PATH),
            "exists": False,
            "expected_schema_version": SCHEMA_VERSION,
            "expected_migration_id": MIGRATION_ID,
            "schema_ok": False,
        }
    row = read_retry(
        lambda conn: conn.execute(
            "SELECT schema_version, migration_id, applied_at, tool_version, manifest_hash "
            "FROM schema_version WHERE id = ?",
            ("current",),
        ).fetchone()
    )
    if row is None:
        return {
            "db_path": shown_path(DB_PATH),
            "exists": True,
            "expected_schema_version": SCHEMA_VERSION,
            "expected_migration_id": MIGRATION_ID,
            "schema_ok": False,
            "reason": word('runtime.database_lifecycle.answer.schema_version_row_missing'),
        }
    expected_manifest_hash = utc_text_hash(schema_manifest())
    return {
        "db_path": shown_path(DB_PATH),
        "exists": True,
        "schema_version": row[0],
        "migration_id": row[1],
        "applied_at": row[2],
        "tool_version": row[3],
        "manifest_hash": row[4],
        "expected_schema_version": SCHEMA_VERSION,
        "expected_migration_id": MIGRATION_ID,
        # Diagnostic identity: write admission classifies live objects on the transaction's
        # connection. A manifest mismatch alone is identity drift, not evidence of shape drift.
        "expected_manifest_hash": expected_manifest_hash,
        "manifest_match": row[4] == expected_manifest_hash,
        "schema_ok": int(row[0]) == SCHEMA_VERSION and row[1] == MIGRATION_ID,
    }


def ensure_schema() -> None:
    """Write-gate: raises DENIED_DB_ABSENT / DENIED_SCHEMA_STATUS / DENIED_SCHEMA_DRIFT.

    Ordinary record reads do not consult this write gate.

    Creating a database is reconcile's deliberate job, never a side effect of the first operation that
    happens to need one. A database that is absent where one was expected is a fault (a wrong
    workspace root, an unmounted drive, an interrupted delete) and silently standing up an empty
    replacement hides that fault behind a system that looks healthy while every prior record is
    gone. Report it instead, and let the owner decide whether to create or to investigate."""
    if not DB_PATH.exists():
        raise KaizenDenied(
            "DENIED_DB_ABSENT",
            {
                "db_path": shown_path(DB_PATH),
                "required_action": (
                    word('core.manage.database.create_deliberately', reconcile_command=command('manage', 'database', 'reconcile'))
                ),
            },
            exit_code=2,
        )
    from kaizen_components.database_lifecycle.queries_and_integrity import read_retry

    read_retry(_admit_write_connection)


def _admit_write_connection(conn: Any) -> schema_difference.SchemaDifference:
    """Classify and admit one live schema on the caller's connection.

    ``write_tx`` calls this after ``BEGIN IMMEDIATE`` and before the caller's operation, so the
    catalogue verdict and write share one connection and transaction. The manifest identity is
    diagnostic only: live declared objects are classified on every attempted write.
    """

    try:
        difference = schema_difference.classify(conn)
    except Exception as error:
        raise attach_denial(KaizenDenied(
            "DENIED_SCHEMA_CLASSIFICATION",
            {
                "reason": shown_error(error),
                "db_path": shown_path(DB_PATH),
                "required_action": word('core.manage.database.classification', check_command=command('verify', 'database', 'check')),
            },
        ), reason=error) from error
    if difference.blocking:
        raise KaizenDenied(
            "DENIED_SCHEMA_DRIFT",
            {
                "db_path": shown_path(DB_PATH),
                "divergent": [
                    row for row in schema_difference.conditions(difference, now())
                    if row["code"] == schema_difference.SHAPE_DIVERGENT
                ],
                "required_action": (
                    word('core.manage.database.divergent', check_command=command('verify', 'database', 'check'))
                ),
            },
            exit_code=2,
        )
    if difference.missing:
        raise KaizenDenied(
            "DENIED_SCHEMA_STATUS",
            {
                "db_path": shown_path(DB_PATH),
                "missing_tables": list(difference.missing_tables),
                "missing_views": list(difference.missing_views),
                "missing_columns": [f"{table}.{column}" for table, column in difference.missing_columns],
                "required_action": word('core.manage.database.missing', reconcile_command=command('manage', 'database', 'reconcile')),
            },
            exit_code=2,
        )
    try:
        stamp = conn.execute(
            "SELECT schema_version, migration_id FROM schema_version WHERE id = 'current'"
        ).fetchone()
    except Exception as error:
        stamp = None
        status_source = display.capture(error, conversion='s')
        status_reason = status_source.canonical
    else:
        status_source = display.capture(display.text('core.manage.database.status_reason'))
        status_reason = status_source.canonical
    if stamp is None or int(stamp[0]) != SCHEMA_VERSION or stamp[1] != MIGRATION_ID:
        raise attach_denial(KaizenDenied(
            "DENIED_SCHEMA_STATUS",
            {
                "reason": status_reason,
                "db_path": shown_path(DB_PATH),
                "required_action": word('core.manage.database.status', check_command=command('verify', 'database', 'check'), reconcile_command=command('manage', 'database', 'reconcile')),
            },
            exit_code=2,
        ), reason=status_source)
    return difference
