"""Scratch database fixtures for the explorer tests: a numbered directory beneath the test run root, one SQLite file built
by the standard library and one built by pyturso, each holding two related tables, a 5,000-row table with null and JSON
values, a view, an index, and a trigger; the standard-library file also carries a WITHOUT ROWID table with a composite key.
A records fixture shaped like a control-database table (prefixed text ids, a content hash, ISO 8601 timestamps, a state
enumeration under CHECK IN, flags under CHECK IN (0, 1), a JSON payload, prose, a path, counts, a blob, and null-heavy
optional columns) is built separately so the counts of the first fixture stay.

The catalog-view helpers at the end belong to no single test module: the window checks and the catalog pane checks both
read the counted rows and both assert the Rows column stays in view, and they read the view through whatever object is
handed to them rather than importing the toolkit, so this module stays importable without it."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path

from kaizen_components.workspace_allocation import allocate_test_component, cleanup_test_context, resolve_test_context

REPO_ROOT = Path(__file__).resolve().parents[2]
COMPONENT = "database_explorer"
ROW_COUNT = 5000
PARENT_COUNT = 3
NULL_LABEL_EVERY = 10
JSON_PAYLOAD_EVERY = 3
SCHEMA = (
    "CREATE TABLE parents(id INTEGER PRIMARY KEY, name TEXT NOT NULL, note TEXT)",
    "CREATE TABLE children(id INTEGER PRIMARY KEY, parent_id INTEGER NOT NULL REFERENCES parents(id), "
    "label TEXT, amount REAL, payload TEXT)",
    "CREATE INDEX children_parent ON children(parent_id)",
    "CREATE VIEW child_labels AS SELECT id, label FROM children",
    "CREATE TRIGGER children_touch AFTER INSERT ON children BEGIN "
    "UPDATE parents SET note = note WHERE id = NEW.parent_id; END",
)
PAIRS_SCHEMA = ("CREATE TABLE pairs(left_key TEXT NOT NULL, right_key TEXT NOT NULL, weight INTEGER, "
                "PRIMARY KEY(left_key, right_key)) WITHOUT ROWID")
PAIR_ROWS = (("a", "1", 1), ("a", "2", 2), ("b", "1", 3), ("b", "2", 4), ("c", "1", 5), ("c", "2", 6))
CHILD_COLUMNS = ("id", "parent_id", "label", "amount", "payload")
RECORD_COUNT = 60
RECORD_STATES = ("draft", "active", "completed", "failed", "canceled")
CREATOR_KINDS = ("human", "model", "deterministic_tool")
RECORDS_SCHEMA = (
    "CREATE TABLE records(id TEXT PRIMARY KEY, plan_id TEXT, content_hash TEXT NOT NULL, created_at TEXT NOT NULL, "
    "updated_at TEXT, state TEXT NOT NULL CHECK (state IN ('draft', 'active', 'completed', 'failed', 'canceled')), "
    "creator_kind TEXT NOT NULL, completed INTEGER NOT NULL CHECK (completed IN (0, 1)), "
    "is_current INTEGER NOT NULL DEFAULT 1, payload_json TEXT CHECK (payload_json IS NULL OR json_valid(payload_json)), "
    "summary TEXT, body TEXT, source_path TEXT, byte_count INTEGER, score REAL, attachment BLOB, note TEXT)"
)
RECORD_COLUMNS = ("id", "plan_id", "content_hash", "created_at", "updated_at", "state", "creator_kind", "completed",
                  "is_current", "payload_json", "summary", "body", "source_path", "byte_count", "score", "attachment",
                  "note")
RECORD_BODY = "body line " * 40


def scratch_directory(case) -> Path:
    """A fresh numbered directory beneath the inherited run root; a root allocated here is removed with the case."""
    context = resolve_test_context(REPO_ROOT)
    if context.outer:
        case.addCleanup(cleanup_test_context, context)
    return allocate_test_component(context, COMPONENT)


def child_rows():
    """Every children row: a null label on every tenth row and a JSON payload on every third."""
    for index in range(1, ROW_COUNT + 1):
        label = None if index % NULL_LABEL_EVERY == 0 else f"label {index:05d}"
        payload = json.dumps({"index": index, "even": index % 2 == 0}) if index % JSON_PAYLOAD_EVERY == 0 else None
        yield index, (index % PARENT_COUNT) + 1, label, index / 8, payload


def fill(execute, with_pairs: bool) -> None:
    for statement in SCHEMA:
        execute(statement)
    if with_pairs:
        execute(PAIRS_SCHEMA)
    for index in range(1, PARENT_COUNT + 1):
        execute("INSERT INTO parents(id, name, note) VALUES (?, ?, ?)", (index, f"parent {index}", None))
    for row in child_rows():
        execute("INSERT INTO children(id, parent_id, label, amount, payload) VALUES (?, ?, ?, ?, ?)", row)
    if with_pairs:
        for row in PAIR_ROWS:
            execute("INSERT INTO pairs(left_key, right_key, weight) VALUES (?, ?, ?)", row)


def build_sqlite_fixture(path: Path) -> Path:
    connection = sqlite3.connect(str(path))
    try:
        with connection:
            fill(connection.execute, with_pairs=True)
    finally:
        connection.close()
    return path


def record_digest(index: int) -> str:
    return hashlib.sha256(str(index).encode("ascii")).hexdigest()


def record_rows():
    """Every records row, deterministic from its index: ids carry a prefix, every fourth plan_id and every third
    updated_at are null, states cycle, every second row carries a JSON payload, every fourth a long body, every tenth
    a blob, and every fifteenth a note."""
    for index in range(1, RECORD_COUNT + 1):
        digest = record_digest(index)
        state = RECORD_STATES[index % len(RECORD_STATES)]
        payload = {"index": index, "tags": ["a", "b"][: index % 3], "nested": {"even": index % 2 == 0}}
        yield (
            f"rec_20260914{index:06d}_{digest[:10]}",
            None if index % 4 == 0 else f"p_20260914{index % 7:06d}_{digest[10:20]}",
            digest,
            f"2026-09-{1 + index % 14:02d}T{index % 24:02d}:{(index * 7) % 60:02d}:{(index * 13) % 60:02d}Z",
            None if index % 3 == 0 else f"2026-09-14T{index % 24:02d}:00:00Z",
            state,
            CREATOR_KINDS[index % len(CREATOR_KINDS)],
            1 if state == "completed" else 0,
            0 if index % 5 == 0 else 1,
            json.dumps(payload) if index % 2 == 0 else None,
            f"Record {index} summarises the {state} state of its plan. " * 2,
            RECORD_BODY if index % 4 == 0 else None,
            f"work/20260914{index:04d}_records/record_{index}.md" if index % 2 == 0 else None,
            index * 1024,
            index / 7,
            bytes([index % 256]) * 8 if index % 10 == 0 else None,
            f"note {index}" if index % 15 == 0 else None,
        )


def build_records_fixture(path: Path) -> Path:
    """The records table added to the file at path, created when the file is new."""
    connection = sqlite3.connect(str(path))
    try:
        with connection:
            connection.execute(RECORDS_SCHEMA)
            connection.executemany(
                f"INSERT INTO records({', '.join(RECORD_COLUMNS)}) VALUES ({', '.join('?' * len(RECORD_COLUMNS))})",
                list(record_rows()))
    finally:
        connection.close()
    return path


def build_turso_fixture(path: Path) -> Path:
    """pyturso cannot create a WITHOUT ROWID table, so this file carries every object except pairs."""
    import turso

    connection = turso.connect(str(path), isolation_level=None)
    try:
        connection.execute("BEGIN")
        fill(connection.execute, with_pairs=False)
        connection.execute("COMMIT")
    finally:
        connection.close()
    return path


COUNTED_GROUPS = (0, 1)


def counted_rows(proxy) -> list:
    """The name index of every row under the Tables and Views groups, the rows that carry a count."""
    return [proxy.index(row, 0, proxy.index(group, 0)) for group in COUNTED_GROUPS
            for row in range(proxy.rowCount(proxy.index(group, 0)))]


def assert_counts_in_view(case, tree, names) -> None:
    """Every Rows cell lies inside the tree viewport and the tree does not scroll sideways."""
    width = tree.viewport().width()
    for index in names:
        cell = tree.visualRect(index.siblingAtColumn(1))
        case.assertTrue(cell.left() >= 0 and cell.right() < width, f"{index.data()} {cell} {width}")
    case.assertFalse(tree.horizontalScrollBar().isVisible())


def file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sidecar_sizes(path: Path) -> dict[str, int]:
    """Sizes of the main file and any journal sidecar, so a refused write can be shown to have changed nothing."""
    return {candidate.name: candidate.stat().st_size for candidate in path.parent.glob(path.name + "*")}
