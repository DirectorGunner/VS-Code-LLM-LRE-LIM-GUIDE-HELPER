"""Isolated two-phase tests for the scoped pre-Q12 vector reset."""

from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests._harness import REPO_ROOT, kaizen
from tests._fixture_isolation import inherited_test_root
from kaizen_components.code_vectors.legacy_reset import inspect_legacy_reset, reset_legacy_corpus
from kaizen_components.denials import KaizenDenied


WORK_ROOT = inherited_test_root()


class CodeVectorsResetTest(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory(dir=WORK_ROOT)
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        rc, payload = kaizen(self.root, "K1")
        self.assertEqual(rc, 0, payload)
        self.conn = sqlite3.connect(self.root / "AI" / "db" / "kaizen.db")
        self.addCleanup(self.conn.close)
        self._seed_legacy_state()

    def _seed_legacy_state(self) -> None:
        now = "2026-07-29T00:00:00+00:00"
        self.conn.execute(
            "INSERT INTO vector_corpora "
            "(corpus_id,corpus_type,shard_path,index_state,funnel_pid,funnel_started_at,updated_at) "
            "VALUES ('code-audit','code','AI/db/vectors/code-audit.db','ready',424242,?,?)",
            (now, now),
        )
        self.conn.execute(
            "INSERT INTO verification_code_inventory_state "
            "(state_id,inventory_revision,updated_at) VALUES (1,7,?)",
            (now,),
        )
        self.conn.execute(
            "INSERT INTO verification_code_directories "
            "(directory_id,parent_directory_id,path,path_casefold,name,name_casefold,updated_at) "
            "VALUES (1,NULL,'','','','',?)",
            (now,),
        )
        self.conn.execute(
            "CREATE TABLE verification_code_file_vector_profiles(profile_key INTEGER PRIMARY KEY)"
        )
        self.conn.execute("INSERT INTO verification_code_file_vector_profiles VALUES (9)")
        self.conn.execute(
            "CREATE TABLE verification_code_reranker_profiles(profile_key INTEGER PRIMARY KEY)"
        )
        self.conn.execute("INSERT INTO verification_code_reranker_profiles VALUES (11)")
        self.conn.commit()
        shard = self.root / "AI" / "db" / "vectors" / "code-audit.db"
        shard.parent.mkdir(parents=True, exist_ok=True)
        shard.write_bytes(b"legacy vector payload")
        Path(str(shard) + "-wal").write_bytes(b"legacy sidecar")
        runtime = self.root / "AI" / "runtime" / "orchestration" / "vector" / "code-audit"
        runtime.mkdir(parents=True)
        (runtime / "funnel.json").write_text(
            json.dumps({"pid": 424242, "corpus_id": "code-audit"}),
            encoding="utf-8",
        )
        (runtime / "funnel.token").write_text("legacy-token", encoding="utf-8")

    def _q11_rows(self) -> tuple[list[tuple[object, ...]], list[tuple[object, ...]]]:
        state = self.conn.execute(
            "SELECT * FROM verification_code_inventory_state ORDER BY rowid"
        ).fetchall()
        directories = self.conn.execute(
            "SELECT * FROM verification_code_directories ORDER BY rowid"
        ).fetchall()
        return state, directories

    def test_reset_requires_exact_inspection_and_preserves_q11(self) -> None:
        runtime = self.root / "AI" / "runtime" / "orchestration" / "vector" / "code-audit"
        before = self._q11_rows()

        def clean_shutdown(corpus_id: str) -> bool:
            self.assertEqual(corpus_id, "code-audit")
            (runtime / "funnel.json").unlink()
            (runtime / "funnel.token").unlink()
            return True

        with mock.patch(
            "kaizen_components.code_vectors.legacy_reset.pid_alive",
            side_effect=[True, True, True, False],
        ):
            report = inspect_legacy_reset(self.conn, self.root)
            self.assertEqual(report["registry_row"]["corpus_id"], "code-audit")
            self.assertTrue(report["shard_exists"])
            self.assertEqual(len(report["sidecars"]), 1)
            self.assertTrue(report["funnel_live"])
            with self.assertRaises(KaizenDenied) as denied:
                reset_legacy_corpus(self.conn, self.root, "0" * 64, shutdown=clean_shutdown)
            self.assertEqual(denied.exception.code, "DENIED_Q12_LEGACY_RESET_CONFIRMATION")
            result = reset_legacy_corpus(
                self.conn,
                self.root,
                report["confirmation_sha256"],
                shutdown=clean_shutdown,
            )

        self.conn.commit()
        self.assertEqual(result["status"], "OK")
        self.assertFalse(result["old_vector_data_recoverable"])
        self.assertEqual(self._q11_rows(), before)
        self.assertIsNone(
            self.conn.execute(
                "SELECT 1 FROM vector_corpora WHERE corpus_id='code-audit'"
            ).fetchone()
        )
        replacement = self.conn.execute(
            "SELECT shard_path,index_state FROM vector_corpora WHERE corpus_id='code-vectors'"
        ).fetchone()
        self.assertEqual(replacement, ("AI/db/vectors/code-vectors.db", "empty"))
        old_objects = {
            row[0]
            for row in self.conn.execute(
                "SELECT name FROM sqlite_master WHERE name LIKE 'verification_code_%vector%' "
                "OR name='verification_code_reranker_profiles'"
            ).fetchall()
        }
        self.assertEqual(old_objects, set())
        self.assertFalse((self.root / "AI" / "db" / "vectors" / "code-audit.db").exists())
        self.assertFalse(Path(str(self.root / "AI" / "db" / "vectors" / "code-audit.db") + "-wal").exists())
        self.assertFalse(runtime.exists())


if __name__ == "__main__":
    unittest.main()
