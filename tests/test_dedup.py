"""O5 lab-dedup: the OFFLINE evidence path (cluster over STORED evidence_chunks.embedding with no
backend/network), the markdown + reports-row write, the no-mutation guarantee, and the deny paths.

Vectors are seeded directly as Turso vector32 blobs, so the offline path is exercised without loading
any embedding model. Runs on an isolated KAIZEN_REPO_ROOT plane (never the real AI/db)."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tests._harness import REPO_ROOT, IsolatedDBTest  # noqa: E402

# get_embedding_backend() -> None: Ollama selector with no model = unconfigured, no torch import.
_UNCONFIGURED = {"KAIZEN_EMBED_BACKEND": "ollama", "KAIZEN_EMBED_MODEL": ""}


_SEED_SHARD = r'''
import json, sys
from kaizen_components import vector_store
from kaizen_components.code_vectors.shard_schema import encode_blob, pack_f32

vectors = json.loads(sys.argv[1])
rows = [
    {"chunk_id": f"ch_dedup_{i}", "embedding_model": "test-embed", "dim": len(vec),
     "embedding_b64": encode_blob(pack_f32(vec)), "created_at": "2026-07-07T00:00:00+00:00", "is_test": 1}
    for i, vec in enumerate(vectors)
]
print(vector_store.upsert("evidence", rows, mode="replace"))
'''


def _seed_evidence_vectors(root, db_path: str, vectors: list[list[float]]) -> list[str]:
    """Insert one evidence document and chunk per vector; embeddings go to the evidence corpus shard
    through its funnel (a subprocess carries KAIZEN_REPO_ROOT so the seam targets the test plane)."""
    import os
    import sqlite3
    import subprocess

    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            "INSERT INTO evidence_documents "
            "(id, created_at, origin_kind, origin_ref, backend, summary, body, content_hash, is_test) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("doc_dedup_test", "2026-07-07T00:00:00+00:00", "file", "fixture://dedup", "test",
             "dedup fixture", "", "h_doc", 1),
        )
        ids: list[str] = []
        for i, vec in enumerate(vectors):
            cid = f"ch_dedup_{i}"
            conn.execute(
                "INSERT INTO evidence_chunks "
                "(id, created_at, document_id, chunk_index, text, chunker, content_hash) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (cid, "2026-07-07T00:00:00+00:00", "doc_dedup_test", i, f"chunk {i} text", "recursive", f"h_{i}"),
            )
            ids.append(cid)
        conn.commit()
    finally:
        conn.close()
    env = dict(os.environ)
    env["KAIZEN_REPO_ROOT"] = str(root)
    proc = subprocess.run(
        [sys.executable, "-c", _SEED_SHARD, json.dumps(vectors)],
        capture_output=True, text=True, timeout=60, cwd=str(REPO_ROOT), env=env,
    )
    if proc.returncode != 0:
        raise AssertionError(f"shard seed failed: {proc.stderr or proc.stdout}")
    return ids


def _count(db_path: str, sql: str) -> int:
    import sqlite3

    conn = sqlite3.connect(db_path)
    try:
        return int(conn.execute(sql).fetchone()[0])
    finally:
        conn.close()


class DedupEvidenceOfflineTest(IsolatedDBTest):
    def _db_path(self) -> str:
        return str(self.k1_payload["schema"]["db_path"])

    def test_evidence_clusters_from_stored_vectors_no_backend(self):
        db = self._db_path()
        # two near-identical + one orthogonal -> exactly one cluster of 2
        _seed_evidence_vectors(self.root, db, [[1.0, 0.0, 0.0], [0.99, 0.01, 0.0], [0.0, 1.0, 0.0]])

        rc, p = self.kz("O5", "--kind", "evidence", "--threshold", "0.9", env=_UNCONFIGURED)
        self.assertEqual(rc, 0, p)                              # OFFLINE: no backend required
        self.assertEqual(p.get("source"), "stored-embeddings", p)
        self.assertEqual(p.get("clusters"), 1, p)
        self.assertEqual(set(p.get("top_clusters", [[]])[0]), {"ch_dedup_0", "ch_dedup_1"}, p)
        self.assertTrue(p.get("path"), p)                      # a markdown report was written
        self.assertEqual(_count(db, "SELECT COUNT(*) FROM reports WHERE report_type='dedup'"), 1, p)
        # O5 never merges or mutates: the source chunks are all still present.
        self.assertEqual(_count(db, "SELECT COUNT(*) FROM evidence_chunks"), 3, p)

    def test_evidence_no_stored_embeddings_denies_without_backend(self):
        # No seeded vectors + no backend -> the fallback needs a backend to embed from text.
        rc, p = self.kz("O5", "--kind", "evidence", env=_UNCONFIGURED)
        self.assertEqual(rc, 2, p)
        self.assertEqual(p.get("code"), "DENIED_BACKEND_UNCONFIGURED", p)

    def test_threshold_must_be_within_cosine_range(self):
        for threshold in ("-0.01", "1.01"):
            with self.subTest(threshold=threshold):
                rc, payload = self.kz("O5", "--kind", "evidence", "--threshold", threshold, env=_UNCONFIGURED)
                self.assertEqual(rc, 2, payload)
                self.assertEqual(payload.get("code"), "DENIED_DEDUP_THRESHOLD", payload)

    def test_dimension_tie_uses_lower_dimension_and_reports_drops(self):
        db = self._db_path()
        _seed_evidence_vectors(self.root, db, [
            [1.0, 0.0], [0.99, 0.01],
            [1.0, 0.0, 0.0], [0.99, 0.01, 0.0],
        ])
        rc, payload = self.kz("O5", "--kind", "evidence", "--threshold", "0.9", env=_UNCONFIGURED)
        self.assertEqual(rc, 0, payload)
        self.assertEqual(payload["records"], 2, payload)
        self.assertEqual(payload["dropped_dimension_mismatch"], 2, payload)
        self.assertEqual(set(payload["top_clusters"][0]), {"ch_dedup_0", "ch_dedup_1"}, payload)

    def test_gotcha_without_backend_denies(self):
        rc, p = self.kz("O5", "--kind", "gotcha", env=_UNCONFIGURED)
        self.assertEqual(rc, 2, p)
        self.assertEqual(p.get("code"), "DENIED_BACKEND_UNCONFIGURED", p)


if __name__ == "__main__":
    unittest.main()
