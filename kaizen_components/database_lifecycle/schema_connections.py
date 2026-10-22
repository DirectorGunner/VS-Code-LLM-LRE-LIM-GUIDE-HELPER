"""Control database connections, timestamps, and record ids."""

from __future__ import annotations

from typing import Any, NoReturn

from kaizen_components.denial_display import attach_denial
from kaizen_components.language_text import word

from ..db_support import (
    ATTEMPTS,
    DB_PATH,
    KaizenDenied,
    datetime,
    is_retryable,
    retry_delay,
    sqlite3,
    time,
    timezone,
    uuid,
)


def now() -> str:
    """UTC ISO-8601 timestamp string (trivial/optional)."""
    return datetime.now(timezone.utc).isoformat()


def new_id(prefix: str) -> str:
    """Id format `<prefix>_<UTC YYYYMMDDHHMMSS>_<10 hex>`; durable-record primary keys."""
    return f"{prefix}_{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}_{uuid.uuid4().hex[:10]}"


def allocate_agent_event_sequence(conn: Any, agent_run_id: str) -> NoReturn:
    """Reject the retired generic execution-event stream through its temporary internal call seam."""

    del conn
    raise KaizenDenied(
        "DENIED_LEGACY_EXECUTION_STREAM_RETIRED",
        {
            "agent_run_id": agent_run_id,
            "required_action": (
                word('runtime.database_lifecycle.required_action.use_typed_session_turns')
            ),
        },
        exit_code=2,
    )


def _connect_write(*, create: bool, path=None):
    """Open the control database for writes without creating any parent directory. path names another control
    database, such as Kaizen's own for the project registry; omitted, the selected project's."""

    last_error: Exception | None = None
    attempts_made = 0
    for attempt in range(1, ATTEMPTS + 1):
        attempts_made = attempt
        conn = None
        try:
            mode = "rwc" if create else "rw"
            uri = f"{(DB_PATH if path is None else path).resolve(strict=False).as_uri()}?mode={mode}"
            conn = sqlite3.connect(uri, timeout=5.0, isolation_level=None, uri=True)
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA busy_timeout=5000")
            conn.execute("PRAGMA synchronous=FULL")
            conn.execute("PRAGMA temp_store=MEMORY")
            return conn
        except Exception as error:
            last_error = error
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass
            if not is_retryable(error) or attempt == ATTEMPTS:
                break
            time.sleep(retry_delay(attempt - 1))
    raise attach_denial(KaizenDenied(
        "DENIED_DB_CONNECT_RETRY_EXHAUSTED",
        {
            "attempts": attempts_made,
            "reason": str(last_error),
            "retryable": bool(last_error and is_retryable(last_error)),
            "required_action": word('core.manage.database.connect_retry'),
        },
    ), reason=last_error) from last_error


def connect():
    """Open an existing control database for writes; reconcile alone may create the database plane."""

    return _connect_write(create=False)


def _connect_initialize():
    """Reconcile-only opener that may create the control database file in its already-created parent."""

    return _connect_write(create=True)


def connect_readonly(*, database_path=None):
    """Open the existing control database through SQLite ``mode=ro`` without journal mutation."""

    last_error: Exception | None = None
    attempts_made = 0
    for attempt in range(1, ATTEMPTS + 1):
        attempts_made = attempt
        conn = None
        try:
            selected_path = DB_PATH if database_path is None else database_path
            uri = f"{selected_path.resolve(strict=False).as_uri()}?mode=ro"
            conn = sqlite3.connect(uri, timeout=5.0, isolation_level=None, uri=True)
            conn.execute("PRAGMA busy_timeout=5000")
            conn.execute("PRAGMA temp_store=MEMORY")
            conn.execute("PRAGMA query_only=ON")
            return conn
        except Exception as error:
            last_error = error
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass
            if not is_retryable(error) or attempt == ATTEMPTS:
                break
            time.sleep(retry_delay(attempt - 1))
    raise attach_denial(KaizenDenied(
        "DENIED_DB_READ_CONNECT_RETRY_EXHAUSTED",
        {
            "attempts": attempts_made,
            "reason": str(last_error),
            "retryable": bool(last_error and is_retryable(last_error)),
            "required_action": word('core.manage.database.readable'),
        },
    ), reason=last_error) from last_error
