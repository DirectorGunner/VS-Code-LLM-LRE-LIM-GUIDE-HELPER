"""Declare the test timing table and its reads and writes: one row per test module holding the seconds its last run
took, updated in place on every run, because it is a measurement and not a record of history.

The registry derives each module's runtime class from its row against `tests.verbose_threshold_seconds` in
configuration.toml, and a module with no row is fast.
"""

from __future__ import annotations

from typing import Any, Mapping

TEST_TIMING_TABLES: tuple[str, ...] = ("test_timing",)

TEST_TIMING_DDL: tuple[str, ...] = (
    """
CREATE TABLE IF NOT EXISTS test_timing (
    module TEXT PRIMARY KEY CHECK (length(trim(module)) BETWEEN 1 AND 256),
    last_seconds REAL NOT NULL CHECK (last_seconds >= 0),
    runs INTEGER NOT NULL CHECK (runs >= 1),
    measured_at TEXT NOT NULL CHECK (length(trim(measured_at)) > 0)
)
""".strip(),
)

TIMING_COLUMNS: tuple[str, ...] = ("last_seconds", "runs", "measured_at")


def record_timings(conn: Any, timings: Mapping[str, float], measured_at: str) -> int:
    """Write each module's measured seconds over its row, counting the run; returns the rows written."""

    for module, seconds in timings.items():
        conn.execute(
            "INSERT INTO test_timing (module, last_seconds, runs, measured_at) VALUES (?, ?, 1, ?) "
            "ON CONFLICT(module) DO UPDATE SET last_seconds=excluded.last_seconds, runs=runs+1, "
            "measured_at=excluded.measured_at",
            (module, float(seconds), measured_at),
        )
    return len(timings)


def read_timings(conn: Any) -> dict[str, dict[str, Any]]:
    """Every module's row, keyed by module."""

    return {
        str(row[0]): dict(zip(TIMING_COLUMNS, (float(row[1]), int(row[2]), str(row[3]))))
        for row in conn.execute("SELECT module, last_seconds, runs, measured_at FROM test_timing ORDER BY module")
    }


__all__ = ["TEST_TIMING_DDL", "TEST_TIMING_TABLES", "TIMING_COLUMNS", "read_timings", "record_timings"]
