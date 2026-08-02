"""Corpus registry (ARC-053): the control database's sole catalog of vector corpora.

One row per corpus: identity, type, shard path, embedding-model identity/revision, index state,
and the live funnel endpoint facts (pid + runtime dir). Corpus granularity is the user's choice
at any time — rows are data, never a hardcoded layout. The registry table rides the control-DB
schema manifest; shard files themselves live under AI/db/vectors/ and are ARC-051 derived data.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .denials import KaizenDenied
from .paths import DB_ROOT, REPO_ROOT

VECTORS_ROOT = DB_ROOT / "vectors"
FUNNEL_RUNTIME_ROOT = REPO_ROOT / "AI" / "runtime" / "orchestration" / "vector"

VECTOR_CORPORA_DDL = """
    CREATE TABLE IF NOT EXISTS vector_corpora (
        corpus_id      TEXT PRIMARY KEY CHECK (length(trim(corpus_id)) > 0),
        corpus_type    TEXT NOT NULL CHECK (corpus_type IN ('evidence','code')),
        shard_path     TEXT NOT NULL CHECK (length(trim(shard_path)) > 0),
        model_identity TEXT,
        model_revision TEXT,
        index_state    TEXT NOT NULL DEFAULT 'empty' CHECK (index_state IN ('empty','building','ready')),
        funnel_pid     INTEGER,
        funnel_started_at TEXT,
        updated_at     TEXT NOT NULL CHECK (length(trim(updated_at)) > 0)
    )
"""

# The two corpora this repo starts with (S2 ruling). Rows are seeded idempotently at K1 so the
# registry is never empty; users add/remove corpora as their own choice from here on.
DEFAULT_CORPORA = (
    ("code-vectors", "code", "code-vectors.db"),
    ("evidence", "evidence", "evidence.db"),
)


def seed_default_corpora(conn: Any, now: str) -> None:
    """Idempotently insert the default corpus rows on an open control-DB connection (K1 path)."""
    for corpus_id, corpus_type, filename in DEFAULT_CORPORA:
        conn.execute(
            "INSERT OR IGNORE INTO vector_corpora (corpus_id, corpus_type, shard_path, updated_at)"
            " VALUES (?, ?, ?, ?)",
            (corpus_id, corpus_type, f"AI/db/vectors/{filename}", now),
        )


def corpus_row(corpus_id: str) -> dict[str, Any]:
    """Read one corpus row; DENIED_VECTOR_CORPUS_UNKNOWN when absent."""
    from . import db

    row = db.fetch_one(
        "SELECT corpus_id, corpus_type, shard_path, model_identity, model_revision, index_state,"
        " funnel_pid, funnel_started_at FROM vector_corpora WHERE corpus_id = ?",
        (corpus_id,),
    )
    if row is None:
        raise KaizenDenied(
            "DENIED_VECTOR_CORPUS_UNKNOWN",
            {"corpus_id": corpus_id, "required_action": "register the corpus in vector_corpora first"},
            exit_code=2,
        )
    return {
        "corpus_id": row[0],
        "corpus_type": row[1],
        "shard_path": row[2],
        "model_identity": row[3],
        "model_revision": row[4],
        "index_state": row[5],
        "funnel_pid": row[6],
        "funnel_started_at": row[7],
    }


def list_corpora() -> list[dict[str, Any]]:
    from . import db

    rows = db.fetch_all(
        "SELECT corpus_id, corpus_type, shard_path, index_state, funnel_pid FROM vector_corpora"
        " ORDER BY corpus_id",
    )
    return [
        {"corpus_id": r[0], "corpus_type": r[1], "shard_path": r[2], "index_state": r[3], "funnel_pid": r[4]}
        for r in rows
    ]


def record_funnel(corpus_id: str, pid: int | None, started_at: str | None) -> None:
    """Record (or clear, with pid=None) the live funnel process facts for a corpus."""
    from . import db

    def op(conn: Any, _attempt: int) -> None:
        conn.execute(
            "UPDATE vector_corpora SET funnel_pid = ?, funnel_started_at = ?, updated_at = ?"
            " WHERE corpus_id = ?",
            (pid, started_at, db.now(), corpus_id),
        )

    db.write_tx(op)


def set_index_state(corpus_id: str, index_state: str) -> None:
    from . import db

    def op(conn: Any, _attempt: int) -> None:
        conn.execute(
            "UPDATE vector_corpora SET index_state = ?, updated_at = ? WHERE corpus_id = ?",
            (index_state, db.now(), corpus_id),
        )

    db.write_tx(op)


def shard_file(row: dict[str, Any]) -> Path:
    """Absolute shard path for a registry row (stored repo-relative for portability)."""
    path = Path(str(row["shard_path"]))
    return path if path.is_absolute() else (REPO_ROOT / path)


def funnel_runtime_dir(corpus_id: str) -> Path:
    """Per-corpus runtime dir for the funnel's pidfile, token, and transport endpoint files."""
    return FUNNEL_RUNTIME_ROOT / corpus_id
