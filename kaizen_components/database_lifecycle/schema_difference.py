"""Classify the difference between the engine's declared control schema and a live database (ARC-067).

A schema difference is not one fault. Four classes behave differently and only one of them may stop
work: an object the engine declares and the database lacks is APPLIED; an object the database holds
and the engine never declared is REPORTED; a declared object whose live shape differs FAILS CLOSED,
because that class alone lets a write succeed and store a value the engine will misread; and a stored
identity that differs while every declared object matches its declared shape RECONCILES.

Object comparison is the authority here and the stored manifest hash is only a fast path. The hash
covers the engine's DDL *text* plus its input set, so removing an input shifts it while leaving every
table byte-identical. A classifier that read the hash as the verdict would call that a fault; reading
the objects says what it is -- an identity-input change -- and it reconciles. This is the load-bearing
half of ARC-067's "Classification MUST be over declared and live objects rather than over the stored
identity hash", and it is why ``reconcilable`` ignores the hash entirely.

The declared side is obtained by MATERIALISING the DDL into an in-memory database and reading it back
through ``PRAGMA table_info``, not by parsing SQL text. The comparison is then between two databases
built by the same driver, so a shape the driver accepts one way and reports another cannot produce a
phantom divergence. The additive overlay (``ADDITIVE_COLUMNS`` / ``ADDITIVE_INDEX_SQL``) is applied
to that in-memory database too: those columns are deliberately outside ``ddl_sha256``, but they are
still declared, and omitting them would report every ``is_test`` column as unexpected.

Scope, stated rather than implied. Tables, views (by presence), and table columns are compared.
Indexes are not: every declared index is re-issued as ``CREATE INDEX IF NOT EXISTS`` on every K1, so a
missing one is already applied, and the report vocabulary this feeds names tables and columns only.
"""

from __future__ import annotations

import sqlite3
from typing import Any, NamedTuple

from ..db_support import (
    ADDITIVE_COLUMNS,
    ADDITIVE_INDEX_SQL,
    DDL,
    INDEXES,
    _PROVIDER_IO_LEGACY_TABLE,
)

# Condition codes carried into the partitioned integrity report and rendered in the notification
# centre. Deliberately DISJOINT from the Q12 `vector-*` set: the Bell is one surface fed by several
# authorities (UIX-063), and a schema fact routed through a vector status action would be attributed
# to an authority that does not own it.
UNEXPECTED_TABLE = "schema-unexpected-table"
UNEXPECTED_COLUMN = "schema-unexpected-column"
SHAPE_DIVERGENT = "schema-shape-divergent"
CONDITION_CODES: tuple[str, ...] = (UNEXPECTED_TABLE, UNEXPECTED_COLUMN, SHAPE_DIVERGENT)

# The Bell's own projection width, mirrored so a repository holding a large undeclared set cannot
# widen a notification payload. The full counts travel beside the bounded list.
MAX_CONDITIONS = 16

# Not an object anybody declared or failed to declare: this is the rename target
# ``_migrate_provider_io_entries`` holds between its RENAME and its DROP, so a classification taken
# mid-migration would otherwise report the engine's own scaffolding as an undeclared table.
_TRANSIENT_TABLES = frozenset({_PROVIDER_IO_LEGACY_TABLE})

_declared_cache: dict[str, Any] | None = None


class ColumnShape(NamedTuple):
    """The four axes ``PRAGMA table_info`` reports and ``ALTER TABLE ADD COLUMN`` can reproduce."""

    type: str
    notnull: int
    default: str | None
    pk: int


class Divergence(NamedTuple):
    """One declared column whose live shape is not its declared shape."""

    table: str
    column: str
    declared: ColumnShape
    observed: ColumnShape


class SchemaDifference(NamedTuple):
    """Every difference between the declared schema and one live database, classified.

    The four classes are not mutually exclusive -- a database can hold an undeclared table AND a
    divergent column -- so this carries the findings and derives the two verdicts callers need
    (``blocking`` for the write gate, ``reconcilable`` for the stamp) rather than collapsing to a
    single label that would have to pick a winner.
    """

    missing_tables: tuple[str, ...]
    missing_views: tuple[str, ...]
    missing_columns: tuple[tuple[str, str], ...]
    unexpected_tables: tuple[str, ...]
    unexpected_columns: tuple[tuple[str, str], ...]
    divergent: tuple[Divergence, ...]

    @property
    def blocking(self) -> bool:
        """Divergent shape alone stops work (ARC-067); nothing else in this report may."""

        return bool(self.divergent)

    @property
    def missing(self) -> bool:
        return bool(self.missing_tables or self.missing_views or self.missing_columns)

    @property
    def reconcilable(self) -> bool:
        """Every declared object present with its declared shape.

        Undeclared objects deliberately do NOT block reconciliation: ARC-067 scopes the reconcile
        precondition to *declared* objects, and a database carrying an extra table says nothing about
        whether the engine's own declarations are satisfied.
        """

        return not self.blocking and not self.missing

    @property
    def aligned(self) -> bool:
        return self.reconcilable and not self.unexpected_tables and not self.unexpected_columns

    @property
    def classes(self) -> tuple[str, ...]:
        """The difference classes present, in the order ARC-067 states them."""

        found = []
        if self.missing:
            found.append("expected_additive")
        if self.unexpected_tables or self.unexpected_columns:
            found.append("unexpected")
        if self.divergent:
            found.append("divergent")
        return tuple(found)


#: No difference at all -- the answer for a database that does not exist yet.
EMPTY = SchemaDifference((), (), (), (), (), ())


def _normalized_type(value: Any) -> str:
    return " ".join(str(value or "").split()).upper()


def _read_objects(conn: Any) -> dict[str, Any]:
    """Tables with their column shapes, and view names, from one open database."""

    tables: dict[str, dict[str, ColumnShape]] = {}
    views: set[str] = set()
    rows = conn.execute(
        "SELECT type, name FROM sqlite_master WHERE type IN ('table','view') "
        "AND name NOT LIKE 'sqlite_%' ORDER BY type, name"
    ).fetchall()
    for kind, name in rows:
        if name in _TRANSIENT_TABLES:
            continue
        if kind == "view":
            views.add(str(name))
            continue
        tables[str(name)] = {
            str(row[1]): ColumnShape(_normalized_type(row[2]), int(row[3]), row[4], int(row[5]))
            for row in conn.execute(f'PRAGMA table_info("{name}")').fetchall()
        }
    return {"tables": tables, "views": views}


def declared_objects() -> dict[str, Any]:
    """The engine's declared objects, materialised once per process from the DDL itself.

    Cached because ``DDL``/``INDEXES``/``ADDITIVE_COLUMNS`` are module constants: the declared side
    cannot move inside a process, and rebuilding it per write gate would charge sixty-seven CREATE
    statements to every classification.
    """

    global _declared_cache
    if _declared_cache is None:
        conn = sqlite3.connect(":memory:")
        try:
            for statement in DDL:
                conn.execute(statement)
            # Mirrors schema_lifecycle._apply_additive_columns, including its skip-on-failure: an
            # entry the engine silently declines to apply to a real database is equally not declared
            # here, so the two sides cannot disagree about the overlay.
            for table, column, coldef in ADDITIVE_COLUMNS:
                try:
                    existing = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
                    if column not in existing:
                        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {coldef}")
                except Exception:  # noqa: BLE001 -- an undeclarable overlay entry is not declared
                    continue
            for statement in (*INDEXES, *ADDITIVE_INDEX_SQL):
                conn.execute(statement)
            _declared_cache = _read_objects(conn)
        finally:
            conn.close()
    return _declared_cache


def classify(conn: Any) -> SchemaDifference:
    """Classify one open control database against the engine's declared objects."""

    declared = declared_objects()
    live = _read_objects(conn)
    declared_tables: dict[str, dict[str, ColumnShape]] = declared["tables"]
    live_tables: dict[str, dict[str, ColumnShape]] = live["tables"]

    missing_tables = tuple(sorted(set(declared_tables) - set(live_tables)))
    missing_views = tuple(sorted(declared["views"] - live["views"]))
    unexpected_tables = tuple(sorted(set(live_tables) - set(declared_tables)))
    missing_columns: list[tuple[str, str]] = []
    unexpected_columns: list[tuple[str, str]] = []
    divergent: list[Divergence] = []
    for table in sorted(set(declared_tables) & set(live_tables)):
        declared_columns = declared_tables[table]
        live_columns = live_tables[table]
        missing_columns.extend((table, name) for name in sorted(set(declared_columns) - set(live_columns)))
        unexpected_columns.extend((table, name) for name in sorted(set(live_columns) - set(declared_columns)))
        for name in sorted(set(declared_columns) & set(live_columns)):
            if declared_columns[name] != live_columns[name]:
                divergent.append(Divergence(table, name, declared_columns[name], live_columns[name]))
    return SchemaDifference(
        missing_tables=missing_tables,
        missing_views=missing_views,
        missing_columns=tuple(missing_columns),
        unexpected_tables=unexpected_tables,
        unexpected_columns=tuple(unexpected_columns),
        divergent=tuple(divergent),
    )


def _column_declaration(shape: ColumnShape) -> str:
    """The ``ADD COLUMN`` body for a declared column, on the axes this module compares.

    Type, nullability and default are reproduced exactly. A CHECK constraint written inside a CREATE
    TABLE body is NOT reconstructed -- ``PRAGMA table_info`` does not report one, and parsing the
    stored SQL to recover it would make this module a SQL parser. The repository's own convention is
    that any column which must reach a warm database is declared in ``ADDITIVE_COLUMNS`` with its
    full text; this path exists for the columns that convention missed.
    """

    parts = [shape.type or "TEXT"]
    if shape.notnull:
        parts.append("NOT NULL")
    if shape.default is not None:
        parts.append(f"DEFAULT {shape.default}")
    return " ".join(parts)


def apply_missing_columns(conn: Any, difference: SchemaDifference) -> tuple[str, ...]:
    """Add declared columns a warm table lacks, extending the ADDITIVE_COLUMNS mechanism.

    ``CREATE TABLE IF NOT EXISTS`` never alters a live table and ``_apply_additive_columns`` walks
    only the hand-maintained overlay, so a column added to a CREATE TABLE body reaches fresh
    databases and no warm one. This closes that gap using the same ALTER the overlay uses.

    A column SQLite cannot add this way -- a PRIMARY KEY, or NOT NULL with no default -- is left
    missing rather than forced. The database then still lacks a declared object, ``reconcilable``
    stays false, and the stamp is not moved to claim a shape that was not reached.
    """

    declared_tables = declared_objects()["tables"]
    applied: list[str] = []
    for table, column in difference.missing_columns:
        shape = declared_tables.get(table, {}).get(column)
        if shape is None or shape.pk:
            continue
        try:
            conn.execute(
                f'ALTER TABLE "{table}" ADD COLUMN "{column}" {_column_declaration(shape)}'
            )
        except Exception:  # noqa: BLE001 -- unaddable column stays missing and blocks the restamp
            continue
        applied.append(f"{table}.{column}")
    return tuple(applied)


def conditions(difference: SchemaDifference, checked_at: str) -> list[dict[str, Any]]:
    """The bounded ``code``/``state``/``scope`` rows this difference contributes to the Bell.

    Missing declared objects emit nothing: K1 applies them, so a condition would describe a state
    that no longer exists by the time anyone could read it.
    """

    rows: list[dict[str, Any]] = []
    for name in difference.unexpected_tables:
        rows.append({"code": UNEXPECTED_TABLE, "state": "warning", "scope": "repository",
                     "subject": name, "checked_at": checked_at})
    for table, column in difference.unexpected_columns:
        rows.append({"code": UNEXPECTED_COLUMN, "state": "warning", "scope": "repository",
                     "subject": f"{table}.{column}", "checked_at": checked_at})
    for item in difference.divergent:
        rows.append({"code": SHAPE_DIVERGENT, "state": "blocked", "scope": "repository",
                     "subject": f"{item.table}.{item.column}",
                     "declared": _column_declaration(item.declared),
                     "observed": _column_declaration(item.observed),
                     "checked_at": checked_at})
    return rows


def section(difference: SchemaDifference, checked_at: str, *, identity_only: bool = False) -> dict[str, Any]:
    """The ``schema`` block of the partitioned integrity report and of the K2 read.

    ``identity_only`` is supplied by the caller rather than derived here: it is a statement about the
    stored manifest hash, and this module deliberately never reads one.
    """

    rows = conditions(difference, checked_at)
    return {
        "evaluated": True,
        "evaluated_at": checked_at,
        "classes": list((("identity_only",) if identity_only and not difference.classes else ())
                        + difference.classes),
        "blocking": difference.blocking,
        "reconcilable": difference.reconcilable,
        "missing_tables": list(difference.missing_tables),
        "missing_views": list(difference.missing_views),
        "missing_columns": [f"{table}.{column}" for table, column in difference.missing_columns],
        "condition_count": len(rows),
        "conditions": rows[:MAX_CONDITIONS],
    }


def unevaluated(reason: str) -> dict[str, Any]:
    """The block for a catalogue this scan could not read. No verdict, in either direction.

    ``blocking`` and ``reconcilable`` are null rather than false: ARC-063 bars reporting an inferred
    clean OR faulted state about data that was not read, and "no declared object differs" is exactly
    such a claim. The same shape the derived-vector plane uses for an unscanned shard.
    """

    return {
        "evaluated": False,
        "evaluated_at": None,
        "classes": [],
        "blocking": None,
        "reconcilable": None,
        "missing_tables": [],
        "missing_views": [],
        "missing_columns": [],
        "condition_count": 0,
        "conditions": [],
        "reason": reason,
    }
