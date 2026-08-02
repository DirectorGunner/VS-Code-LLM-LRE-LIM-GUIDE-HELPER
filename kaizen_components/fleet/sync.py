"""fleet.db connection opener — plain stdlib sqlite3 WAL (concurrency-target migration, W6/CP-4).

turso.sync merge replication is REMOVED: last-writer-wins merge cannot carry a governance ledger, and
the CP-4 rulings replace it with explicit hub-style event exchange over control_http through the
tailnet (star on the current main; SHA-256 integrity only, no auth or signing on the wire). This
module now owns exactly one job: opening fleet.db as a shared cross-thread sqlite3 handle.

A pre-migration fleet.db carries the pyturso-stamped header stdlib sqlite3 refuses. fleet.db is
DISPOSABLE BY DESIGN (re-bootstrap from the hub ledger), so an unreadable file is renamed aside to
``fleet.db.turso-retired`` and a fresh database is created — never silently deleted.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path


def open_connection(db_path: str) -> sqlite3.Connection:
    """Open fleet.db as ONE shared cross-thread handle (the FleetStore RLock serializes access).

    ``check_same_thread=False`` is required: the ThreadingHTTPServer workers, loopback threads, and
    the daemon thread all reach the single held connection. ``isolation_level=None`` keeps explicit
    BEGIN/COMMIT blocks (the store's _write) the only transactions."""
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        return _connect(path)
    except sqlite3.DatabaseError:
        retired = path.parent / (path.name + ".turso-retired")
        if retired.exists():
            retired.unlink()
        path.replace(retired)
        for suffix in ("-wal", "-shm", "-log"):
            sidecar = path.parent / (path.name + suffix)
            if sidecar.exists():
                sidecar.unlink()
        return _connect(path)


def open_readonly_connection(db_path: str) -> sqlite3.Connection:
    """Open an existing fleet database without creating files or mutating journal configuration."""
    path = Path(db_path).resolve(strict=True)
    connection = sqlite3.connect(
        f"{path.as_uri()}?mode=ro&immutable=1",
        uri=True,
        timeout=5.0,
        isolation_level=None,
        check_same_thread=False,
    )
    try:
        connection.execute("PRAGMA busy_timeout=5000")
        connection.execute("PRAGMA temp_store=MEMORY")
        connection.execute("PRAGMA query_only=ON")
    except sqlite3.DatabaseError:
        connection.close()
        raise
    return connection


def _connect(path: Path) -> sqlite3.Connection:
    # connect() opens lazily; an unreadable file surfaces at the first PRAGMA. Close the handle
    # before re-raising or the re-bootstrap rename hits the still-open file on Windows.
    conn = sqlite3.connect(str(path), timeout=5.0, isolation_level=None, check_same_thread=False)
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=5000")
        conn.execute("PRAGMA synchronous=NORMAL")
    except sqlite3.DatabaseError:
        conn.close()
        raise
    return conn
