"""Retained ordinary-work allocation and reconciliation cases."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from kaizen_components.db_schema_test_data import CONTROL_TEST_DATA_DDL
from kaizen_components.test_data_store import (
    TestDataError,
    allocate_tracked_work_directory,
    record_temp_allocation,
    update_temp_allocation,
    validate_run_id,
)


RUN_ID = "20260801T123456123456Z"
STAMP = "2026-08-01T12:34:56.123456Z"


def _database(statements: tuple[str, ...]) -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:", isolation_level=None)
    for statement in statements:
        conn.execute(statement)
    return conn


class RetainedAllocationPart:
    """Assertions for the retained control allocation row and its filesystem materialization."""

    def test_control_temp_allocation_is_exact_and_reconciled_explicitly(self) -> None:
        conn = _database(CONTROL_TEST_DATA_DDL)
        try:
            recorded = record_temp_allocation(
                conn,
                run_id=RUN_ID,
                allocation_kind="ordinary_work",
                subject="schema_review",
                relative_path=f"AI/work/{RUN_ID}/schema_review",
                ownership_state="materialized",
                cleanup_state="retained",
                created_at=STAMP,
            )
            self.assertEqual(recorded["run_id"], RUN_ID)
            with self.assertRaises(TestDataError):
                record_temp_allocation(
                    conn,
                    run_id="20260801T123456123457Z",
                    allocation_kind="ordinary_work",
                    subject="schema_review",
                    relative_path="AI/work/wrong/schema_review",
                    ownership_state="materialized",
                    cleanup_state="retained",
                    created_at=STAMP,
                )
            updated = update_temp_allocation(
                conn,
                allocation_id=recorded["allocation_id"],
                ownership_state="reconciled",
                cleanup_state="cleaned",
                cleanup_time="2026-08-01T13:00:00.000000Z",
            )
            self.assertEqual(updated["cleanup_state"], "cleaned")
            self.assertNotEqual(updated["integrity_sha256"], recorded["integrity_sha256"])
        finally:
            conn.close()

    def test_strict_gregorian_run_id_validation(self) -> None:
        self.assertEqual(validate_run_id(RUN_ID), RUN_ID)
        for invalid in (
            "20260230T123456123456Z",
            "20260801T246000123456Z",
            "20260801t123456123456z",
            "20260801T12345612345Z",
        ):
            with self.assertRaises(TestDataError):
                validate_run_id(invalid)

    def test_tracked_allocator_rejects_missing_work_root_before_database_access(self) -> None:
        repository = self.sandbox / "missing-root-repository"
        repository.mkdir()
        with (
            mock.patch("kaizen_components.db.write_tx") as write_tx,
            self.assertRaises(TestDataError),
        ):
            allocate_tracked_work_directory(
                work_root=repository / "AI" / "work",
                subject="schema_review",
            )
        write_tx.assert_not_called()

    def test_tracked_allocator_rejects_a_non_active_repository_work_root(self) -> None:
        work_root = self.sandbox / "different-repository" / "AI" / "work"
        work_root.mkdir(parents=True)
        with (
            mock.patch("kaizen_components.db.write_tx") as write_tx,
            self.assertRaisesRegex(TestDataError, "active repository"),
        ):
            allocate_tracked_work_directory(work_root=work_root, subject="schema_review")
        write_tx.assert_not_called()

    def test_tracked_allocator_materializes_one_consistent_directory_and_row(self) -> None:
        repository = self.sandbox / "consistent-repository"
        work_root = repository / "AI" / "work"
        work_root.mkdir(parents=True)
        conn = _database(CONTROL_TEST_DATA_DDL)

        def write(operation):
            conn.execute("BEGIN IMMEDIATE")
            try:
                result = operation(conn, 1)
                conn.execute("COMMIT")
                return result
            except BaseException:
                conn.execute("ROLLBACK")
                raise

        try:
            with (
                mock.patch("kaizen_components.paths.WORK_ROOT", work_root),
                mock.patch("kaizen_components.db.write_tx", side_effect=write),
                mock.patch("kaizen_components.db.read_retry", side_effect=lambda operation: operation(conn)),
            ):
                result = allocate_tracked_work_directory(
                    work_root=work_root,
                    subject="schema_review",
                    now=datetime(2026, 8, 1, 12, 34, 56, 123456, tzinfo=timezone.utc),
                )
            self.assertEqual(result["state"], "consistent")
            self.assertEqual(result["run_id"], RUN_ID)
            self.assertTrue(Path(result["path"]).is_dir())
            stored = conn.execute(
                'SELECT run_id,subject,relative_path FROM "temp" WHERE allocation_id = ?',
                (result["allocation_id"],),
            ).fetchone()
            self.assertEqual(stored, (RUN_ID, "schema_review", f"AI/work/{RUN_ID}/schema_review"))
        finally:
            conn.close()
