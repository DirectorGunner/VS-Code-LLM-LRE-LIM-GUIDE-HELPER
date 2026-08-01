"""Offline coverage for the is_test marker + K7 purge-test (no model load). --test flags a record as
removable; K7 deletes ONLY is_test=1 rows (roots + their descendants), leaves normal records alone, and
is idempotent. Two layers: (1) a real op (B5, regex-only) threads --test end to end; (2) a table-agnostic
sweep proves K7's purge cascade covers EVERY root record table plus a revision child."""

from __future__ import annotations

import hashlib
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root -> import db_schema
from tests._harness import IsolatedDBTest  # noqa: E402
from kaizen_components.db_schema import TEST_ROOT_TABLES  # noqa: E402


def _insert_generic(conn, table: str, tag: str, is_test: int) -> str:
    """Insert a minimal valid row into `table` (satisfying every NOT-NULL-without-default column with a
    placeholder) plus is_test. Returns the row id; finite-vocabulary fields use their valid seed value."""
    names, vals = [], []
    row_id = f"{table}_{tag}"
    for _cid, name, ctype, notnull, dflt, pk in conn.execute(f"PRAGMA table_info({table})").fetchall():
        if name == "is_test":
            names.append(name); vals.append(is_test); continue
        # include PKs too: "id TEXT PRIMARY KEY" reports notnull=0, but we must supply it (unique + FK link)
        if not (pk or (notnull and dflt is None)):
            continue  # nullable non-PK with a default/none -> omit
        names.append(name)
        upper = (ctype or "").upper()
        if name == "id":
            vals.append(row_id)
        # Composite-PK root (capability_snapshots has PK (workspace_root, engine_id), no `id`): the keep
        # and drop rows must differ on the PK, so disambiguate one PK column by tag.
        elif pk and name == "workspace_root":
            vals.append(f"ws_{tag}")
        elif pk and name == "engine_id":
            vals.append("local_llm")
        elif table == "skill_context_syncs" and name == "status":
            vals.append("complete")
        # ARC-068 receipts: `client_request_id` is the PK (so keep/drop must differ on it) and both
        # `operation` and `state` carry CHECK vocabularies that a placeholder cannot satisfy.
        elif table == "session_request_receipts" and name == "client_request_id":
            vals.append(f"chat:{tag}")
        elif table == "session_request_receipts" and name == "operation":
            vals.append("session/turn")
        elif table == "session_request_receipts" and name == "state":
            vals.append("accepted")
        # ARC-068 intents: keyed on `intent_id` rather than `id`, so the keep and drop rows must
        # differ there; `operation` carries the same CHECK vocabulary the receipt's does.
        elif table == "session_request_intents" and name == "intent_id":
            vals.append(row_id)
        elif table == "session_request_intents" and name == "operation":
            vals.append("session/turn")
        elif name in ("created_at", "updated_at", "retrieved_at"):
            vals.append("2026-07-07T00:00:00+00:00")
        elif "INT" in upper:
            vals.append(0)
        elif any(t in upper for t in ("REAL", "FLOA", "DOUB")):
            vals.append(0.0)
        else:
            vals.append("x")
    conn.execute(f"INSERT INTO {table} ({', '.join(names)}) VALUES ({', '.join('?' for _ in vals)})", vals)
    return row_id


def _seed_all_tables(db_path: str) -> None:
    """Seed one is_test=0 (keep) + one is_test=1 (drop) row into every root table, plus a revision child
    of the is_test gotcha. Scoped so the connection is closed+released before any CLI subprocess runs."""
    import sqlite3

    conn = sqlite3.connect(db_path)
    for table in TEST_ROOT_TABLES:
        _insert_generic(conn, table, "keep", 0)
        _insert_generic(conn, table, "drop", 1)
    conn.execute(
        "INSERT INTO gotcha_revision (id, gotcha_id, created_at, revision_number, summary, body, status, content_hash) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        ("gr_drop", "gotcha_drop", "2026-07-07T00:00:00+00:00", 1, "s", "b", "active", "h"),
    )
    conn.commit()
    conn.close()


def _table_counts(db_path: str) -> dict:
    """Read {table: (is_test_count, keep_count)} + the revision-orphan flag; connection scoped + closed."""
    import sqlite3

    conn = sqlite3.connect(db_path)
    try:
        counts = {
            table: (
                conn.execute(f"SELECT COUNT(*) FROM {table} WHERE is_test = 1").fetchone()[0],
                conn.execute(f"SELECT COUNT(*) FROM {table} WHERE is_test = 0").fetchone()[0],
            )
            for table in TEST_ROOT_TABLES
        }
        counts["_gr_orphan"] = conn.execute("SELECT COUNT(*) FROM gotcha_revision WHERE id = 'gr_drop'").fetchone()[0]
        return counts
    finally:
        conn.close()


class PurgeTestOpTest(IsolatedDBTest):
    """K7 isolation and cascade coverage proving only is_test root records are purged across every governed table."""
    def test_k7_purges_only_test_flagged_records(self):
        rc, keep = self.kz("B5", "--prompt", "normal record alice@example.com")   # is_test=0 -> kept
        self.assertEqual(rc, 0, keep)
        rc, marked = self.kz("B5", "--prompt", "throwaway bob@example.com", "--test")  # is_test=1 -> purgeable
        self.assertEqual(rc, 0, marked)

        rc, purged = self.kz("K7")
        self.assertEqual(rc, 0, purged)
        self.assertEqual(purged.get("purged", {}).get("pii_scan"), 1, purged)     # only the flagged row
        self.assertEqual(purged.get("total"), 1, purged)                          # normal record NOT counted

        rc, again = self.kz("K7")                                                 # idempotent
        self.assertEqual(rc, 0, again)
        self.assertEqual(again.get("total"), 0, again)

    def test_k7_on_empty_db_is_zero(self):
        rc, p = self.kz("K7")
        self.assertEqual(rc, 0, p)
        self.assertEqual(p.get("total"), 0, p)

    def test_k7_counts_child_rows_marked_test_even_when_parents_are_not(self):
        import gc
        import sqlite3

        db_path = str(self.k1_payload["schema"]["db_path"])
        conn = sqlite3.connect(db_path)
        try:
            created = "2026-07-16T00:00:00+00:00"
            conn.execute(
                "INSERT INTO evidence_documents(id,created_at,origin_kind,origin_ref,backend,summary,body,content_hash,is_test) VALUES (?,?,?,?,?,?,?,?,0)",
                ("doc-keep", created, "file", "fixture://keep", "fixture", "keep", "", "doc-hash"),
            )
            conn.execute(
                "INSERT INTO evidence_chunks(id,created_at,document_id,chunk_index,text,chunker,content_hash) VALUES (?,?,?,?,?,?,?)",
                ("chunk-keep", created, "doc-keep", 0, "text", "recursive", "chunk-hash"),
            )
            conn.execute(
                "INSERT INTO generative_runs(id,created_at,backend,template,workflow_hash,status,summary,content_hash,is_test) VALUES (?,?,?,?,?,?,?,?,0)",
                ("run-keep", created, "comfyui", "fixture", "workflow", "complete", "keep", "run-hash"),
            )
            conn.execute(
                "INSERT INTO generative_run_routes(run_id,created_at,route,is_test) VALUES (?,?,?,1)",
                ("run-keep", created, "api"),
            )
            conn.commit()
        finally:
            conn.close()
        del conn
        gc.collect()

        rc, purged = self.kz("K7")
        self.assertEqual(rc, 0, purged)
        # chunk embeddings purge through the evidence corpus funnel now; the control-side cascade
        # is proven by the remaining child leg.
        self.assertEqual(purged["purged"]["generative_run_routes"], 1, purged)

    def test_k7_purges_exact_io_before_every_test_session_descendant(self):
        """A test session removes model/provider I/O, events, and its descended run without orphans."""

        import gc
        import sqlite3

        db_path = str(self.k1_payload["schema"]["db_path"])
        conn = sqlite3.connect(db_path)
        try:
            session_id = _insert_generic(conn, "agent_sessions", "mio-drop", 1)
            run_id = _insert_generic(conn, "agent_runs", "mio-keep", 0)
            conn.execute("UPDATE agent_runs SET session_id = ? WHERE id = ?", (session_id, run_id))
            payload = b"{}"
            digest = hashlib.sha256(payload).hexdigest()
            body = json.dumps({
                "model_io_id": "mio-purge",
                "direction": "inbound",
                "boundary_kind": "sdk_message",
                "payload_bytes": len(payload),
                "payload_sha256": digest,
                "previous_delivery_state": None,
                "delivery_state": "committed",
            }, separators=(",", ":"), sort_keys=True)
            conn.execute(
                "INSERT INTO agent_events "
                "(id,created_at,agent_run_id,sequence_no,source_event_id,correlation_id,event_kind,marker,summary,body,content_hash) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (
                    "ae-mio-purge", "2026-07-18T00:00:00+00:00", run_id, 1, "mio-purge-create",
                    "mio-purge", "model_io", "point", "Model I/O inbound sdk_message committed.", body, "hash",
                ),
            )
            conn.execute(
                "INSERT INTO model_io_entries "
                "(id,created_at,session_id,agent_run_id,created_event_id,source_event_id,direction,boundary_kind,"
                "payload_format,payload,payload_sha256,payload_bytes,delivery_state) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    "mio-purge", "2026-07-18T00:00:00+00:00", session_id, run_id, "ae-mio-purge",
                    "sdk-purge", "inbound", "sdk_message", "sdk-json-v1", payload, digest, len(payload), "committed",
                ),
            )
            for event_id, sequence_no, event_kind in (
                ("ae-pio-created", 2, "provider_io"),
                ("ae-pio-projected", 3, "provider_activity"),
            ):
                conn.execute(
                    "INSERT INTO agent_events "
                    "(id,created_at,agent_run_id,sequence_no,source_event_id,event_kind,marker,summary,body,content_hash) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (
                        event_id, "2026-07-18T00:00:00+00:00", run_id, sequence_no,
                        f"{event_id}-source", event_kind, "point", event_kind, "{}", "hash",
                    ),
                )
            conn.execute(
                "INSERT INTO provider_io_entries "
                "(id,created_at,session_id,agent_run_id,created_event_id,projected_event_id,"
                "ingress_event_id,transport_id,provider,vendor_session_root_id,capture_kind,visibility,"
                "display_text,payload_format,payload,payload_sha256,payload_bytes) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    "pio-purge", "2026-07-18T00:00:00+00:00", session_id, run_id,
                    "ae-pio-created", "ae-pio-projected", "ingress-purge", "codex-cli",
                    "codex", "vendor-purge", "assistant_message", "displayed_to_user",
                    "provider output", "provider-event-bytes-v1", payload, digest, len(payload),
                ),
            )
            conn.commit()
        finally:
            conn.close()
        del conn
        gc.collect()

        rc, purged = self.kz("K7")
        self.assertEqual(rc, 0, purged)
        self.assertEqual(purged["purged"]["model_io_entries"], 1, purged)
        self.assertEqual(purged["purged"]["provider_io_entries"], 1, purged)
        conn = sqlite3.connect(db_path)
        try:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM model_io_entries WHERE id='mio-purge'").fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM provider_io_entries WHERE id='pio-purge'").fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM agent_events WHERE id='ae-mio-purge'").fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM agent_sessions WHERE id=?", (session_id,)).fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM agent_runs WHERE id=?", (run_id,)).fetchone()[0], 0)
        finally:
            conn.close()


class ComprehensivePurgeTest(IsolatedDBTest):
    """Every root record table an op writes carries is_test; K7 must purge each one (+ a revision child)."""

    def test_k7_covers_every_root_table_and_a_revision_child(self):
        rc, k1 = self.kz("K1")
        self.assertEqual(rc, 0, k1)
        db = k1["schema"]["db_path"]

        _seed_all_tables(db)  # connection closed before K7 runs (avoids a Windows file lock)

        rc, purged = self.kz("K7")
        self.assertEqual(rc, 0, purged)
        self.assertEqual(purged.get("total"), len(TEST_ROOT_TABLES), purged)  # one is_test row per root table

        counts = _table_counts(db)
        for table in TEST_ROOT_TABLES:
            n_test, n_keep = counts[table]
            self.assertEqual(n_test, 0, f"{table}: an is_test row survived K7")
            self.assertGreaterEqual(n_keep, 1, f"{table}: a non-test row was wrongly purged")
        self.assertEqual(counts["_gr_orphan"], 0, "revision child of an is_test gotcha was not cascade-deleted")

        rc, again = self.kz("K7")  # idempotent
        self.assertEqual(again.get("total"), 0, again)


if __name__ == "__main__":
    unittest.main()
