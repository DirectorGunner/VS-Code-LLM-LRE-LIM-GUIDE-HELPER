"""Isolated Q11 CLI, snapshot, denial, and schema-migration tests."""

from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from tests._harness import REPO_ROOT, kaizen
from tests._fixture_isolation import inherited_test_root
from tests.inventory_allocator_cases.monotonic_file_id import MonotonicFileIdPart
from tests.inventory_allocator_cases.monotonic_line_id import MonotonicLineIdPart
from tests.reconcile_derived_cases.sweep import ReconcileDerivedAuditPart
from tests.shard_maintenance_cases.inline_apply import (
    InlineShardMaintenancePart,
    ShardMaintenanceDenialFieldPart,
    ShardMaintenanceThroughFunnelPart,
)
from kaizen_components.code_audit.tokens import TOKENIZER_RELATIVE_PATH


WORK_ROOT = inherited_test_root()
DEVROOT = REPO_ROOT.parent
FIXED_TOKENIZER = DEVROOT / TOKENIZER_RELATIVE_PATH
ARC = (
    "A code file should stay below a 500 code-line target and MUST stay below 800 code lines. "
    "Every nonblank line SHOULD contain at most 500 Unicode code points and MUST contain at most "
    "800 Unicode code points."
)
ARC_060 = (
    "A code file name and a directory name SHOULD stay at or below 32 characters and "
    "MUST stay at or below 64 characters."
)


@unittest.skipUnless(FIXED_TOKENIZER.is_file(), "fixed Q11 tokenizer is not installed")
class CodeAuditCliTest(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory(dir=WORK_ROOT)
        self.addCleanup(temporary.cleanup)
        self.workspace = Path(temporary.name) / "project"
        self.workspace.mkdir()
        (self.workspace / "docs").mkdir()
        (self.workspace / "docs" / "ARCHITECTURE_main.html").write_text(
            f'<ol><li id="ARC-043">{ARC}</li><li id="ARC-060">{ARC_060}</li></ol>',
            encoding="utf-8",
        )
        (self.workspace / "configuration.toml").write_text(
            'schema_version = 1\n\n[code_audit.filename_review]\nruntime = "llama.cpp"\n'
            'filename_gen_prompt = "Limit {arc_060_should}\\n<source>"\n',
            encoding="utf-8",
        )
        self.source = self.workspace / "main.py"
        self.source.write_text("value = 1\n", encoding="utf-8")
        self.environment = {"DEVROOT": str(DEVROOT)}
        rc, payload = kaizen(self.workspace, "K1", env=self.environment)
        self.assertEqual(rc, 0, payload)

    def _q11(self, *args: str) -> tuple[int, dict[str, object]]:
        return kaizen(self.workspace, "Q11", *args, env=self.environment, timeout=180)

    def _query(self, sql: str, params: tuple[object, ...] = ()) -> list[tuple[object, ...]]:
        connection = sqlite3.connect(str(self.workspace / "AI" / "db" / "kaizen.db"))
        try:
            return connection.execute(sql, params).fetchall()
        finally:
            connection.close()

    def test_complete_snapshot_exit_codes_filters_and_source_exclusion(self) -> None:
        rc, first = self._q11("--action", "audit")
        self.assertEqual(rc, 0, first)
        self.assertTrue(first["complete"])
        self.assertEqual(first["findings"]["must"], 0)
        self.assertEqual(first["reviewer"]["state"], "unconfigured")
        first_run = first["run_id"]

        rc, findings = self._q11(
            "--action", "findings", "--finding-type", "reviewer-unconfigured",
            "--severity", "SHOULD", "--limit", "1", "--offset", "0",
        )
        self.assertEqual(rc, 0, findings)
        self.assertEqual(findings["total"], 1)
        self.assertEqual(findings["last_complete"]["run_id"], first_run)

        self.source.write_text(
            "TOP_SECRET_SOURCE = 1\n\ndef value():\n    return missing_global\n",
            encoding="utf-8",
        )
        rc, second = self._q11("--action", "audit")
        self.assertEqual(rc, 1, second)
        self.assertGreaterEqual(second["findings"]["must"], 1)
        self.assertNotEqual(second["run_id"], first_run)

        rc, status = self._q11("--action", "status")
        self.assertEqual(rc, 0, status)
        self.assertIsNone(status["active_run"])
        self.assertEqual(status["last_complete"]["run_id"], second["run_id"])
        database_bytes = (self.workspace / "AI" / "db" / "kaizen.db").read_bytes()
        self.assertNotIn(b"TOP_SECRET_SOURCE", database_bytes)

    def test_incomplete_and_non_code_runs_retain_last_complete_snapshot(self) -> None:
        rc, complete = self._q11("--action", "audit")
        self.assertEqual(rc, 0, complete)
        authoritative = complete["run_id"]

        note = self.workspace / "notes.md"
        note.write_text("# not code\n", encoding="utf-8")
        rc, denied = self._q11("--action", "audit", "--path", "notes.md")
        self.assertEqual(rc, 2, denied)
        self.assertEqual(denied["code"], "DENIED_CODE_AUDIT_NON_CODE_TARGET")
        self.assertEqual(denied["classification"], "governance-or-documentation")

        rc, missing = kaizen(
            self.workspace,
            "Q11",
            "--action",
            "audit",
            "--dev-root",
            str(self.workspace.parent),
            env=self.environment,
            timeout=180,
        )
        self.assertEqual(rc, 2, missing)
        self.assertEqual(missing["code"], "DENIED_Q11_TOKENIZER")

        rc, status = self._q11("--action", "status")
        self.assertEqual(rc, 0, status)
        self.assertEqual(status["last_complete"]["run_id"], authoritative)
        states = self._query(
            "SELECT state,COUNT(*) FROM verification_code_audit_runs GROUP BY state ORDER BY state"
        )
        self.assertIn(("complete", 1), states)
        self.assertIn(("incomplete", 2), states)

    def test_active_lease_refusal_and_stale_recovery(self) -> None:
        rc, complete = self._q11("--action", "audit")
        self.assertEqual(rc, 0, complete)
        connection = sqlite3.connect(str(self.workspace / "AI" / "db" / "kaizen.db"))
        try:
            connection.execute(
                "INSERT INTO verification_code_audit_runs "
                "(run_id,state,lease_token,scope_json,started_at,heartbeat_at) "
                "VALUES ('held','running','held-lease','{}',?,?)",
                ("2099-01-01T00:00:00+00:00", "2099-01-01T00:00:00+00:00"),
            )
            connection.execute(
                "UPDATE verification_code_audit_state SET active_run_id='held',"
                "lease_token='held-lease',heartbeat_at='2099-01-01T00:00:00+00:00' WHERE state_id=1"
            )
            connection.commit()
        finally:
            connection.close()

        rc, active = self._q11("--action", "audit")
        self.assertEqual(rc, 2, active)
        self.assertEqual(active["code"], "DENIED_Q11_AUDIT_ACTIVE")
        connection = sqlite3.connect(str(self.workspace / "AI" / "db" / "kaizen.db"))
        try:
            connection.execute(
                "UPDATE verification_code_audit_runs SET heartbeat_at=? WHERE run_id='held'",
                ("2000-01-01T00:00:00+00:00",),
            )
            connection.execute(
                "UPDATE verification_code_audit_state SET heartbeat_at=? WHERE state_id=1",
                ("2000-01-01T00:00:00+00:00",),
            )
            connection.commit()
        finally:
            connection.close()

        rc, recovered = self._q11("--action", "audit")
        self.assertEqual(rc, 0, recovered)
        self.assertEqual(
            self._query("SELECT state,failure_code FROM verification_code_audit_runs WHERE run_id='held'"),
            [("interrupted", "STALE_LEASE")],
        )


class InventoryRevisionMigrationTest(unittest.TestCase):
    def test_warm_old_column_is_renamed_without_row_drift(self) -> None:
        temporary = tempfile.TemporaryDirectory(dir=WORK_ROOT)
        self.addCleanup(temporary.cleanup)
        workspace = Path(temporary.name)
        database = workspace / "AI" / "db" / "kaizen.db"
        database.parent.mkdir(parents=True)
        connection = sqlite3.connect(str(database))
        try:
            connection.execute(
                "CREATE TABLE verification_code_inventory_state ("
                "state_id INTEGER PRIMARY KEY,vector_inventory_revision INTEGER NOT NULL,"
                "updated_at TEXT NOT NULL)"
            )
            connection.execute(
                "INSERT INTO verification_code_inventory_state VALUES (1,73,'2026-07-29T00:00:00+00:00')"
            )
            connection.commit()
        finally:
            connection.close()

        rc, payload = kaizen(workspace, "K1")
        self.assertEqual(rc, 0, payload)
        connection = sqlite3.connect(str(database))
        try:
            columns = [
                row[1]
                for row in connection.execute(
                    "PRAGMA table_info(verification_code_inventory_state)"
                ).fetchall()
            ]
            rows = connection.execute(
                "SELECT state_id,inventory_revision,updated_at "
                "FROM verification_code_inventory_state"
            ).fetchall()
        finally:
            connection.close()
        self.assertIn("inventory_revision", columns)
        self.assertNotIn("vector_inventory_revision", columns)
        self.assertEqual(rows, [(1, 73, "2026-07-29T00:00:00+00:00")])


@unittest.skipUnless(FIXED_TOKENIZER.is_file(), "fixed Q11 tokenizer is not installed")
class MonotonicLineIdTest(MonotonicLineIdPart, unittest.TestCase):
    """Mounted here because the Q11 CLI fixture and its tokenizer gate live in this module."""


@unittest.skipUnless(FIXED_TOKENIZER.is_file(), "fixed Q11 tokenizer is not installed")
class MonotonicFileIdTest(MonotonicFileIdPart, unittest.TestCase):
    """Mounted here for the same reason, and beside its ``line_id`` sibling on the same fixture."""


@unittest.skipUnless(FIXED_TOKENIZER.is_file(), "fixed Q11 tokenizer is not installed")
class InlineShardMaintenanceTest(InlineShardMaintenancePart, unittest.TestCase):
    """Mounted here for the same reason: these drive the real Q11 CLI behind its tokenizer gate."""


class ShardMaintenanceDenialFieldTest(ShardMaintenanceDenialFieldPart, unittest.TestCase):
    """No tokenizer gate: this is a pure in-process call with every dependency patched."""


@unittest.skipUnless(FIXED_TOKENIZER.is_file(), "fixed Q11 tokenizer is not installed")
class ShardMaintenanceThroughFunnelTest(ShardMaintenanceThroughFunnelPart, unittest.TestCase):
    """The one case that spawns a real funnel daemon; it proves its own shutdown before teardown."""


@unittest.skipUnless(FIXED_TOKENIZER.is_file(), "fixed Q11 tokenizer is not installed")
class ReconcileDerivedAuditTest(ReconcileDerivedAuditPart, unittest.TestCase):
    """Task 5.4's wiring: the audit-end sweep and the Q12 ``maintenance`` action, through the CLI."""


if __name__ == "__main__":
    unittest.main()
