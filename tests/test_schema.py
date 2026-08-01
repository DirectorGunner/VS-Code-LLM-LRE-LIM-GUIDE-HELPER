"""Schema / DB initialization tests (K1, K2), manifest-drift gating, integrity scan, and the cheap
deterministic half of K4 restore planning."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest

from tests._harness import REPO_ROOT, IsolatedDBTest
from tests.integrity_cases.domain_map import IntegrityDomainMapPart
from tests.integrity_cases.restamp_record_plane import RestampRecordPlanePart
from tests.integrity_cases.startup_safe import StartupSafeScanPart
from tests.integrity_funnel_cases.scan_lifecycle import ScanFunnelLifecyclePart
from tests.db_recovery.hash_and_schema_refusal import RestorePlanHashAndSchemaRefusalPart
from tests.db_recovery.path_refusal import RestorePlanPathRefusalPart
from tests.db_recovery.plan_determinism import RestorePlanDeterminismPart
from tests.schema_difference_cases.classification import SchemaDifferencePart
from tests.schema_identity_cases.tool_version import SchemaIdentityPart
from tests.session_receipt_cases.replay_matrix import ReceiptManifestGatePart
from tests.status_projection_cases.projection import StatusProjectionManifestGatePart
from kaizen_components.db_schema import DDL, MIGRATION_ID, SCHEMA_VERSION, schema_manifest


def _direct_sql(db_path, *statements: str) -> None:
    """Execute raw SQL against the isolated DB in a SEPARATE process.

    The control database is stdlib sqlite3 after the concurrency-target migration; pyturso must
    never open it, because pyturso stamps header bytes 18/19 as 255/255 and stdlib then refuses the
    file. A separate process still exits deterministically, releasing the Windows file handle before
    the next CLI subprocess opens the same database.
    """
    script = (
        "import sqlite3, sys\n"
        "conn = sqlite3.connect(sys.argv[1])\n"
        "for stmt in sys.argv[2:]:\n"
        "    conn.execute(stmt)\n"
        "conn.commit()\n"
        "conn.close()\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", script, str(db_path), *statements],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise AssertionError(f"direct SQL failed: {proc.stderr or proc.stdout}")


def _table_columns(db_path, table: str) -> list[str]:
    """Return ordered column names from the isolated DB out of process, on the stdlib driver."""
    script = (
        "import json, sqlite3, sys\n"
        "conn = sqlite3.connect(sys.argv[1])\n"
        "print(json.dumps([r[1] for r in conn.execute('PRAGMA table_info(' + sys.argv[2] + ')').fetchall()]))\n"
        "conn.close()\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", script, str(db_path), table],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise AssertionError(f"column query failed: {proc.stderr or proc.stdout}")
    return json.loads(proc.stdout)


def _query_rows(db_path, sql: str) -> list[list[object]]:
    """Return JSON-safe rows for one isolated read query in a lock-releasing subprocess."""

    script = (
        "import json, sqlite3, sys\n"
        "conn = sqlite3.connect(sys.argv[1])\n"
        "print(json.dumps([list(r) for r in conn.execute(sys.argv[2]).fetchall()]))\n"
        "conn.close()\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", script, str(db_path), sql],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise AssertionError(f"query failed: {proc.stderr or proc.stdout}")
    return json.loads(proc.stdout)


class SchemaTest(IsolatedDBTest):
    """Schema creation, versioning, and migration compatibility checks."""
    def test_k1_is_idempotent(self):
        # setUp already ran K1 once; a second run must also succeed and stay OK.
        rc, payload = self.kz("K1")
        self.assertEqual(rc, 0, payload)
        self.assertEqual(payload.get("status"), "OK")

    def test_k2_schema_ok(self):
        rc, payload = self.kz("K2")
        self.assertEqual(rc, 0, payload)
        schema = payload.get("schema", {})
        self.assertTrue(schema.get("exists"))
        self.assertTrue(schema.get("schema_ok"), schema)
        self.assertEqual(schema.get("schema_version"), SCHEMA_VERSION)
        # A freshly initialized DB is in sync with its own DDL.
        self.assertTrue(schema.get("manifest_match"), schema)

    def test_db_backup_and_manifest(self):
        rc, _ = self.kz("K3")
        self.assertEqual(rc, 0)
        rc, payload = self.kz("K6")
        self.assertEqual(rc, 0)
        self.assertIn("manifest", payload)

    def test_agent_session_title_is_fresh_and_idempotent_additive(self):
        db_path = self.root / "AI" / "db" / "kaizen.db"
        self.assertIn("title", _table_columns(db_path, "agent_sessions"))
        rc, payload = self.kz("K1")
        self.assertEqual(rc, 0, payload)
        self.assertEqual(_table_columns(db_path, "agent_sessions").count("title"), 1)
        rc, status = self.kz("K2")
        self.assertEqual(rc, 0, status)
        self.assertEqual(status["schema"]["schema_version"], SCHEMA_VERSION)
        self.assertTrue(status["schema"]["manifest_match"], status)

    def test_agent_session_title_repairs_a_warm_pre_column_db(self):
        db_path = self.root / "AI" / "db" / "kaizen.db"
        _direct_sql(db_path, "ALTER TABLE agent_sessions DROP COLUMN title")
        self.assertNotIn("title", _table_columns(db_path, "agent_sessions"))
        rc, payload = self.kz("K1")
        self.assertEqual(rc, 0, payload)
        self.assertEqual(_table_columns(db_path, "agent_sessions").count("title"), 1)


class ThreadRatingSchemaTest(IsolatedDBTest):
    """Authorized manifest-neutral thread-rating columns on fresh and warm schema-v1 databases."""

    def _db_path(self):
        return self.root / "AI" / "db" / "kaizen.db"

    def test_fresh_schema_is_idempotent_and_keeps_manifest_identity(self):
        columns = _table_columns(self._db_path(), "agent_sessions")
        self.assertEqual(columns.count("user_rating"), 1)
        self.assertEqual(columns.count("user_rating_updated_at"), 1)
        before = _query_rows(
            self._db_path(), "SELECT schema_version,migration_id,manifest_hash FROM schema_version WHERE id='current'",
        )[0]
        rc, payload = self.kz("K1")
        self.assertEqual(rc, 0, payload)
        after = _query_rows(
            self._db_path(), "SELECT schema_version,migration_id,manifest_hash FROM schema_version WHERE id='current'",
        )[0]
        self.assertEqual(before, after)
        self.assertEqual(before[:2], [SCHEMA_VERSION, MIGRATION_ID])
        self.assertEqual(_table_columns(self._db_path(), "agent_sessions").count("user_rating"), 1)
        self.assertEqual(_table_columns(self._db_path(), "agent_sessions").count("user_rating_updated_at"), 1)
        rc, status = self.kz("K2")
        self.assertEqual(rc, 0, status)
        self.assertTrue(status["schema"]["manifest_match"], status)

    def test_warm_pre_column_schema_repairs_without_manifest_restamp(self):
        before = _query_rows(
            self._db_path(), "SELECT manifest_hash FROM schema_version WHERE id='current'",
        )[0][0]
        _direct_sql(
            self._db_path(),
            "ALTER TABLE agent_sessions DROP COLUMN user_rating_updated_at",
            "ALTER TABLE agent_sessions DROP COLUMN user_rating",
            "INSERT INTO agent_sessions (id,created_at,controller,mode,auth_mode,state,summary,content_hash) "
            "VALUES ('as_warm_rating','2026-07-20T00:00:00+00:00','kaizen','orchestrate','none','closed','s','h')",
        )
        columns = _table_columns(self._db_path(), "agent_sessions")
        self.assertNotIn("user_rating", columns)
        self.assertNotIn("user_rating_updated_at", columns)
        rc, payload = self.kz("K1")
        self.assertEqual(rc, 0, payload)
        columns = _table_columns(self._db_path(), "agent_sessions")
        self.assertEqual(columns.count("user_rating"), 1)
        self.assertEqual(columns.count("user_rating_updated_at"), 1)
        self.assertEqual(
            _query_rows(
                self._db_path(),
                "SELECT user_rating,user_rating_updated_at FROM agent_sessions WHERE id='as_warm_rating'",
            ),
            [[None, None]],
        )
        after = _query_rows(
            self._db_path(), "SELECT manifest_hash FROM schema_version WHERE id='current'",
        )[0][0]
        self.assertEqual(after, before)
        self.assertTrue(payload["schema"]["manifest_match"], payload)

    def test_rating_check_rejects_invalid_value_without_mutation(self):
        _direct_sql(
            self._db_path(),
            "INSERT INTO agent_sessions (id,created_at,controller,mode,auth_mode,state,summary,content_hash) "
            "VALUES ('as_rating_check','2026-07-20T00:00:00+00:00','kaizen','orchestrate','none','closed','s','h')",
        )
        with self.assertRaises(AssertionError):
            _direct_sql(
                self._db_path(),
                "UPDATE agent_sessions SET user_rating='invalid',user_rating_updated_at='bad' "
                "WHERE id='as_rating_check'",
            )
        rows = _query_rows(
            self._db_path(),
            "SELECT user_rating,user_rating_updated_at FROM agent_sessions WHERE id='as_rating_check'",
        )
        self.assertEqual(rows, [[None, None]])


class SchemaForwardMigrationGateTest(IsolatedDBTest):
    """A forward migration rewrites durable data, so it is the owner's explicit decision rather than
    a side effect of a routine K1. Creating a fresh database and re-running against a current one
    both stay unflagged, because neither moves an existing database forward."""

    def _db_path(self):
        return self.root / "AI" / "db" / "kaizen.db"

    def _stored_version(self) -> int:
        return int(_query_rows(
            self._db_path(), "SELECT schema_version FROM schema_version WHERE id = 'current'"
        )[0][0])

    def _stamp_behind(self) -> None:
        """Stamp one version BELOW the engine baseline, whatever that baseline currently is."""
        _direct_sql(
            self._db_path(),
            f"UPDATE schema_version SET schema_version = {SCHEMA_VERSION - 1}, "
            "migration_id = 'older-baseline' WHERE id = 'current'",
        )

    def test_fresh_create_and_current_rerun_need_no_flag(self):
        rc, first = self.kz("K1")
        self.assertEqual(rc, 0, first)
        self.assertEqual(first["schema"]["schema_version"], SCHEMA_VERSION, first)
        rc, again = self.kz("K1")
        self.assertEqual(rc, 0, again)
        self.assertEqual(again["schema"]["schema_version"], SCHEMA_VERSION, again)

    def test_behind_database_is_refused_without_the_flag(self):
        self._stamp_behind()
        rc, denied = self.kz("K1")
        self.assertEqual(rc, 2, denied)
        self.assertEqual(denied.get("code"), "DENIED_SCHEMA_FORWARD_REQUIRED", denied)
        self.assertEqual(denied.get("stored_schema_version"), SCHEMA_VERSION - 1, denied)
        self.assertEqual(denied.get("engine_schema_version"), SCHEMA_VERSION, denied)
        self.assertIn("--migrate-schema", denied["required_action"])

    def test_refusal_does_not_mutate_the_database(self):
        self._stamp_behind()
        rc, _denied = self.kz("K1")
        self.assertEqual(rc, 2)
        self.assertEqual(self._stored_version(), SCHEMA_VERSION - 1,
                         "a refusal that already migrated the database is not a refusal")

    def test_explicit_flag_applies_the_forward_migration(self):
        self._stamp_behind()
        rc, migrated = self.kz("K1", "--migrate-schema")
        self.assertEqual(rc, 0, migrated)
        self.assertEqual(migrated["schema"]["schema_version"], SCHEMA_VERSION, migrated)
        self.assertEqual(migrated["schema"]["migration_id"], MIGRATION_ID, migrated)
        self.assertTrue(migrated["schema"]["schema_ok"], migrated)
        self.assertEqual(self._stored_version(), SCHEMA_VERSION)

    def test_flag_on_a_current_database_is_a_harmless_noop(self):
        rc, out = self.kz("K1", "--migrate-schema")
        self.assertEqual(rc, 0, out)
        self.assertEqual(out["schema"]["schema_version"], SCHEMA_VERSION, out)


class ManifestDriftGateTest(IsolatedDBTest):
    """A moved manifest identity over an unchanged object set is reconciled, never gated (ARC-067).

    This class asserted the opposite until plan task 3.9: a tampered ``manifest_hash`` denied every
    write until an operator ran ``K1 --restamp-manifest``. Under ARC-067 object comparison is the
    authority and the hash is a fast path, so a hash that moved while every declared object stayed
    identical is an identity-INPUT change and reconciles by itself. The manual restamp keeps its own
    cases below, because it remains the repair for the paths K1 does not reconcile.
    """

    def _db_path(self):
        return self.root / "AI" / "db" / "kaizen.db"

    def test_manifest_only_drift_reconciles_at_k1_and_never_denies_a_write(self):
        _direct_sql(
            self._db_path(),
            "UPDATE schema_version SET manifest_hash = 'tampered-drift-hash' WHERE id = 'current'",
        )

        # Reads still work and report the drift...
        rc, k2 = self.kz("K2")
        self.assertEqual(rc, 0, k2)
        self.assertFalse(k2["schema"]["manifest_match"], k2)
        self.assertTrue(k2["schema"]["schema_ok"], k2)
        # ...and the read surface names the class rather than a fault.
        self.assertEqual(k2["schema_difference"]["classes"], ["identity_only"], k2)
        self.assertIs(k2["schema_difference"]["blocking"], False, k2)
        self.assertEqual(k2["schema_difference"]["conditions"], [], k2)

        # A write BEFORE any repair command must succeed: no write-denied window exists for this class.
        rc, ok = self.kz("G1", "--title", "T", "--summary", "One sentence.", "--body", "x")
        self.assertEqual(rc, 0, ok)

        # The next ordinary K1 reconciles the stamp with no --restamp-manifest step.
        rc, applied = self.kz("K1")
        self.assertEqual(rc, 0, applied)
        self.assertTrue(applied["schema"]["manifest_match"], applied)

    def test_restamp_denied_when_schema_version_mismatch(self):
        # A real migration (wrong migration_id) is NOT drift; restamp must refuse to paper over it.
        _direct_sql(
            self._db_path(),
            "UPDATE schema_version SET migration_id = 'some-future-migration' WHERE id = 'current'",
        )
        rc, denied = self.kz("K1", "--restamp-manifest")
        self.assertEqual(rc, 2, denied)
        self.assertEqual(denied.get("code"), "DENIED_SCHEMA_STATUS", denied)

    def test_restamp_noop_when_already_matching(self):
        rc, restamp = self.kz("K1", "--restamp-manifest")
        self.assertEqual(rc, 0, restamp)
        self.assertFalse(restamp.get("restamped"), restamp)


class IntegrityScanTest(IsolatedDBTest):
    """K1 integrity scanning for orphaned governed references."""
    def _db_path(self):
        return self.root / "AI" / "db" / "kaizen.db"

    def test_clean_db_reports_no_orphans(self):
        rc, payload = self.kz("K1", "--integrity")
        self.assertEqual(rc, 0, payload)
        integ = payload.get("integrity", {})
        self.assertTrue(integ.get("ok"), integ)
        self.assertEqual(integ.get("total_orphans"), 0, integ)
        self.assertGreater(integ.get("relationships_checked", 0), 0, integ)

    def test_orphaned_reference_is_detected(self):
        # eval_scores.eval_run_id -> eval_runs.id, with a run id that does not exist.
        _direct_sql(
            self._db_path(),
            "INSERT INTO eval_scores (id, created_at, eval_run_id, name, data_type, source, content_hash) "
            "VALUES ('es_orphan', '2026-01-01T00:00:00+00:00', 'run_missing', 'n', 'numeric', 'test', 'h')",
        )

        rc, payload = self.kz("K1", "--integrity")
        self.assertEqual(rc, 0, payload)
        integ = payload["integrity"]
        self.assertFalse(integ["ok"], integ)
        self.assertGreaterEqual(integ["total_orphans"], 1, integ)
        pairs = {(r["child"], r["parent"]) for r in integ["orphaned_relationships"]}
        self.assertIn(("eval_scores.eval_run_id", "eval_runs.id"), pairs, integ)

    def test_report_is_typed_partitioned_and_keeps_the_k1_aggregate(self):
        """K1 keeps every aggregate key it has always had and gains the four typed domain blocks."""

        rc, payload = self.kz("K1", "--integrity")
        self.assertEqual(rc, 0, payload)
        integ = payload["integrity"]
        for key in (
            "ok", "total_orphans", "relationships_checked", "orphaned_relationships",
            "invariants", "invariants_checked", "total_invariant_violations",
        ):
            self.assertIn(key, integ, integ)
        self.assertEqual(integ["report_version"], 1, integ)
        self.assertEqual(integ["scan_mode"], "operator-full", integ)
        self.assertTrue(integ["evaluated_at"], integ)
        self.assertEqual(
            sorted(integ["domains"]),
            ["derived_vectors", "model_provider_writes", "q11_inventory", "record_reads"],
            integ,
        )
        self.assertEqual(integ["unmapped"], [], integ)
        # Every reference pair and every invariant the scan ran is attributed to exactly one domain.
        attributed = sum(block["checks"] for block in integ["domains"].values())
        self.assertEqual(
            attributed, integ["relationships_checked"] + len(integ["invariants_checked"]), integ,
        )

    def test_fresh_workspace_reports_derived_vectors_absent_not_degraded(self):
        """No shard was ever built, so there is nothing to be degraded ABOUT (D-05).

        ``absent`` is a verdict, not a gap: the corpus registry and the filesystem answered without a
        funnel, so the block is evaluated, ready, and not retryable.
        """

        rc, payload = self.kz("K1", "--integrity")
        self.assertEqual(rc, 0, payload)
        derived = payload["integrity"]["domains"]["derived_vectors"]
        self.assertEqual(derived["state"], "absent", derived)
        self.assertIs(derived["evaluated"], True, derived)
        self.assertTrue(derived["evaluated_at"], derived)
        self.assertIs(derived["ready"], True, derived)
        self.assertIs(derived["retryable"], False, derived)

    def test_record_orphan_darkens_only_the_record_domain(self):
        """A dangling eval_scores row is a record-plane fault and says nothing about provider writes."""

        _direct_sql(
            self._db_path(),
            "INSERT INTO eval_scores (id, created_at, eval_run_id, name, data_type, source, content_hash) "
            "VALUES ('es_orphan', '2026-01-01T00:00:00+00:00', 'run_missing', 'n', 'numeric', 'test', 'h')",
        )
        rc, payload = self.kz("K1", "--integrity")
        self.assertEqual(rc, 0, payload)
        domains = payload["integrity"]["domains"]
        self.assertIs(domains["record_reads"]["ready"], False, domains)
        self.assertIn(
            "orphaned_reference:eval_scores.eval_run_id->eval_runs.id",
            [failure["invariant"] for failure in domains["record_reads"]["failures"]],
            domains,
        )
        self.assertIs(domains["model_provider_writes"]["ready"], True, domains)
        self.assertIs(domains["q11_inventory"]["ready"], True, domains)

    def test_model_io_orphan_darkens_only_the_model_provider_domain(self):
        """The D15 exchange store's own reference pairs are the ones that gate provider writes."""

        _direct_sql(
            self._db_path(),
            "INSERT INTO model_io_entries "
            "(id,created_at,session_id,agent_run_id,created_event_id,source_event_id,direction,boundary_kind,"
            "payload_format,payload,payload_sha256,payload_bytes,delivery_state) VALUES "
            "('mio-orphan','2026-07-18T00:00:00+00:00','session-missing','run-missing','event-missing','source-1',"
            "'inbound','sdk_message','sdk-json-v1',X'7B7D',"
            "'0000000000000000000000000000000000000000000000000000000000000000',2,'committed')",
        )
        rc, payload = self.kz("K1", "--integrity")
        self.assertEqual(rc, 0, payload)
        domains = payload["integrity"]["domains"]
        block = domains["model_provider_writes"]
        self.assertIs(block["ready"], False, block)
        self.assertIn(
            "orphaned_reference:model_io_entries.session_id->agent_sessions.id",
            [failure["invariant"] for failure in block["failures"]],
            block,
        )
        self.assertIs(domains["record_reads"]["ready"], True, domains)

    def test_domain_failures_carry_no_sample_row_content(self):
        """Domain blocks are forwarded to the boot report: names and counts only, never row values."""

        _direct_sql(
            self._db_path(),
            "INSERT INTO eval_scores (id, created_at, eval_run_id, name, data_type, source, content_hash) "
            "VALUES ('es_orphan', '2026-01-01T00:00:00+00:00', 'leaky_missing_run', 'n', 'numeric', 'test', 'h')",
        )
        rc, payload = self.kz("K1", "--integrity")
        self.assertEqual(rc, 0, payload)
        serialized = json.dumps(payload["integrity"]["domains"])
        self.assertNotIn("sample", serialized)
        self.assertNotIn("leaky_missing_run", serialized)
        for block in payload["integrity"]["domains"].values():
            for failure in block["failures"]:
                self.assertEqual(
                    set(failure), {"id", "invariant", "violations", "severity", "retryable"}, failure,
                )


class ModelIOSchemaTest(IsolatedDBTest):
    """Exact D15 delta, fresh/warm schema-v1 application, and restamp integrity gate."""

    def _db_path(self):
        """Return the isolated Kaizen DB path for direct schema probes."""

        return self.root / "AI" / "db" / "kaizen.db"

    def test_fresh_schema_has_exact_table_indexes_version_and_manifest_membership(self):
        """Fresh K1 creates the authorized table/four indexes without changing version or migration ID."""

        expected_columns = [
            "id", "created_at", "session_id", "agent_run_id", "created_event_id", "turn_id",
            "source_event_id", "direction", "boundary_kind", "payload_format", "payload",
            "payload_sha256", "payload_bytes", "delivery_state",
        ]
        self.assertEqual(_table_columns(self._db_path(), "model_io_entries"), expected_columns)
        indexes = _query_rows(
            self._db_path(),
            "SELECT name FROM sqlite_master WHERE type='index' AND tbl_name='model_io_entries' "
            "AND name LIKE 'idx_model_io_%' ORDER BY name",
        )
        self.assertEqual(
            [row[0] for row in indexes],
            ["idx_model_io_created_event", "idx_model_io_pending", "idx_model_io_session", "idx_model_io_source"],
        )
        # The baseline stays at 1 until the repository has outside adopters; a forward bump only
        # earns its cost when someone else's database must be carried across a shape change.
        self.assertEqual(SCHEMA_VERSION, 1)
        self.assertEqual(MIGRATION_ID, "v1")
        self.assertIn("model_io_entries", schema_manifest()["tables"])

    def test_warm_schema_applies_d15_and_reconciles_in_the_same_k1(self):
        """A warm schema-v1 DB gains D15 and stays writable throughout (ARC-067 expected-additive).

        Inverted by plan task 3.9. This asserted ``manifest_match`` false after K1 and required a
        separate ``--restamp-manifest``; the engine now applies the missing table and reconciles the
        stamp inside the same transaction, which is the whole point of the additive class.
        """

        _direct_sql(
            self._db_path(),
            "DROP TABLE model_io_entries",
            "UPDATE schema_version SET manifest_hash = 'pre-d15-manifest' WHERE id = 'current'",
        )
        rc, applied = self.kz("K1")
        self.assertEqual(rc, 0, applied)
        self.assertTrue(applied["schema"]["manifest_match"], applied)
        self.assertTrue(_table_columns(self._db_path(), "model_io_entries"))
        rc, scanned = self.kz("K1", "--integrity")
        self.assertEqual(rc, 0, scanned)
        self.assertTrue(scanned["integrity"]["ok"], scanned)
        checked = {item["invariant"] for item in scanned["integrity"]["invariants_checked"]}
        self.assertIn("model_io_integrity", checked)
        rc, restamped = self.kz("K1", "--restamp-manifest")
        self.assertEqual(rc, 0, restamped)
        self.assertFalse(restamped["restamped"], restamped)  # already reconciled; nothing left to do
        rc, status = self.kz("K2")
        self.assertEqual(rc, 0, status)
        self.assertTrue(status["schema"]["manifest_match"], status)

    def test_integrity_failure_leaves_old_manifest_visible(self):
        """Restamp refuses orphaned/corrupt model-I/O and does not overwrite the prior manifest hash."""

        _direct_sql(
            self._db_path(),
            "INSERT INTO model_io_entries "
            "(id,created_at,session_id,agent_run_id,created_event_id,source_event_id,direction,boundary_kind,"
            "payload_format,payload,payload_sha256,payload_bytes,delivery_state) VALUES "
            "('mio-bad','2026-07-18T00:00:00+00:00','session-missing','run-missing','event-missing','source-1',"
            "'inbound','sdk_message','sdk-json-v1',X'7B7D','0000000000000000000000000000000000000000000000000000000000000000',2,'committed')",
            "UPDATE schema_version SET manifest_hash = 'pre-d15-manifest' WHERE id = 'current'",
        )
        rc, denied = self.kz("K1", "--restamp-manifest")
        self.assertEqual(rc, 2, denied)
        self.assertEqual(denied["code"], "DENIED_SCHEMA_INTEGRITY", denied)
        stored = _query_rows(self._db_path(), "SELECT manifest_hash FROM schema_version WHERE id='current'")
        self.assertEqual(stored[0][0], "pre-d15-manifest")


class ProviderIOSchemaTest(IsolatedDBTest):
    """Exact provider-I/O additive table, indexes, manifest membership, and integrity registration."""

    def _db_path(self):
        return self.root / "AI" / "db" / "kaizen.db"

    def test_fresh_and_warm_schema_include_provider_io_without_rebuilding_model_io(self):
        expected_columns = [
            "id", "created_at", "session_id", "agent_run_id", "created_event_id",
            "projected_event_id", "ingress_event_id", "transport_id", "provider",
            "vendor_session_root_id", "vendor_thread_id", "vendor_turn_id", "source_event_id",
            "source_sequence", "source_timestamp", "capture_kind", "visibility",
            "display_text", "supersedes_provider_io_id", "payload_format", "payload", "payload_sha256",
            "payload_bytes",
        ]
        self.assertEqual(_table_columns(self._db_path(), "provider_io_entries"), expected_columns)
        indexes = _query_rows(
            self._db_path(),
            "SELECT name FROM sqlite_master WHERE type='index' AND tbl_name='provider_io_entries' "
            "AND name LIKE 'idx_provider_io_%' ORDER BY name",
        )
        self.assertEqual(
            [row[0] for row in indexes],
            [
                "idx_provider_io_created_event", "idx_provider_io_ingress",
                "idx_provider_io_projected_event", "idx_provider_io_session",
                "idx_provider_io_source",
            ],
        )
        self.assertIn("provider_io_entries", schema_manifest()["tables"])
        model_io_columns = _table_columns(self._db_path(), "model_io_entries")
        _direct_sql(
            self._db_path(),
            "DROP TABLE provider_io_entries",
            "UPDATE schema_version SET manifest_hash = 'pre-provider-io-manifest' WHERE id = 'current'",
        )
        rc, applied = self.kz("K1")
        self.assertEqual(rc, 0, applied)
        # 3.9: the dropped declared table is re-created and the stamp reconciled in one K1.
        self.assertTrue(applied["schema"]["manifest_match"], applied)
        self.assertEqual(_table_columns(self._db_path(), "model_io_entries"), model_io_columns)
        rc, scanned = self.kz("K1", "--integrity")
        self.assertEqual(rc, 0, scanned)
        checked = {item["invariant"] for item in scanned["integrity"]["invariants_checked"]}
        self.assertIn("provider_io_exact_append_only", checked)

        provider_ddl = next(
            statement for statement in DDL
            if "CREATE TABLE IF NOT EXISTS provider_io_entries" in statement
        )
        legacy_ddl = provider_ddl.replace(", 'claude-hook'", "").replace(
            "        display_text TEXT NOT NULL,\n", ""
        )
        payload_hash = "0" * 64
        _direct_sql(
            self._db_path(),
            "DROP TABLE provider_io_entries",
            legacy_ddl,
            "INSERT INTO provider_io_entries "
            "(id,created_at,session_id,agent_run_id,created_event_id,projected_event_id,"
            "ingress_event_id,transport_id,provider,vendor_session_root_id,capture_kind,visibility,"
            "payload_format,payload,payload_sha256,payload_bytes) VALUES "
            "('pio-warm','2026-07-22T00:00:00+00:00','session-warm','run-warm','event-created',"
            "'event-projected','ingress-warm','claude-cli','claude','vendor-warm','status',"
            f"'displayed_to_user','provider-event-bytes-v1',X'','{payload_hash}',0)",
        )
        rc, migrated = self.kz("K1")
        self.assertEqual(rc, 0, migrated)
        table_sql = _query_rows(
            self._db_path(),
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='provider_io_entries'",
        )[0][0]
        self.assertIn("'claude-hook'", table_sql)
        self.assertEqual(
            _query_rows(
                self._db_path(),
                "SELECT display_text FROM provider_io_entries WHERE id='pio-warm'",
            )[0][0],
            "[provider-visible content retained in exact capture]",
        )


class CapabilitySnapshotSchemaTest(IsolatedDBTest):
    """ARC-039 capability_snapshots table: fresh K1 creates it, manifest membership + integrity, and a
    warm pre-table DB reconciles inside the K1 that re-creates it (ARC-067 expected-additive)."""

    def _db_path(self):
        return self.root / "AI" / "db" / "kaizen.db"

    def test_fresh_schema_creates_table_with_composite_pk_and_manifest_membership(self):
        expected_columns = [
            "workspace_root", "engine_id", "snapshot_json", "endpoint_config_hash",
            "probed_at", "content_hash", "is_test",
        ]
        self.assertEqual(_table_columns(self._db_path(), "capability_snapshots"), expected_columns)
        # Composite primary key (workspace_root, engine_id): two PK columns reported by table_info.
        pk_cols = _query_rows(
            self._db_path(),
            "SELECT name FROM pragma_table_info('capability_snapshots') WHERE pk > 0 ORDER BY pk",
        )
        self.assertEqual([row[0] for row in pk_cols], ["workspace_root", "engine_id"])
        self.assertIn("capability_snapshots", schema_manifest()["tables"])
        rc, status = self.kz("K2")
        self.assertEqual(rc, 0, status)
        self.assertTrue(status["schema"]["manifest_match"], status)

    def test_warm_pre_table_db_applies_and_reconciles_without_a_manual_restamp(self):
        """Inverted by plan task 3.9: this required a separate ``--restamp-manifest`` to reconcile."""

        # Simulate a warm DB that predates the table: drop it and stamp a stale manifest hash.
        _direct_sql(
            self._db_path(),
            "DROP TABLE capability_snapshots",
            "UPDATE schema_version SET manifest_hash = 'pre-arc054-manifest' WHERE id = 'current'",
        )
        rc, applied = self.kz("K1")  # re-creates the table (CREATE IF NOT EXISTS) and reconciles the stamp
        self.assertEqual(rc, 0, applied)
        self.assertTrue(applied["schema"]["manifest_match"], applied)
        self.assertTrue(_table_columns(self._db_path(), "capability_snapshots"))
        rc, scanned = self.kz("K1", "--integrity")
        self.assertEqual(rc, 0, scanned)
        self.assertTrue(scanned["integrity"]["ok"], scanned)
        rc, status = self.kz("K2")
        self.assertEqual(rc, 0, status)
        self.assertTrue(status["schema"]["manifest_match"], status)


# --- Control durability policy (plan task 2.5) ------------------------------------------------

# ``PRAGMA synchronous`` reads back as an integer, so the policy is asserted by value, not by name.
SYNCHRONOUS_NORMAL = 1
SYNCHRONOUS_FULL = 2


def _engine_probe(repo_root, script: str) -> subprocess.CompletedProcess:
    """Run ``script`` in a child process whose ``KAIZEN_REPO_ROOT`` is the isolated plane.

    Out of process for the same reason ``_direct_sql`` is, plus one of its own: importing the engine
    binds ``paths.REPO_ROOT`` once at import (``paths.py:17-18``), and ``db_support.py:38`` calls
    ``ensure_runtime_dirs()`` at import, which rewrites the process-global ``TEMP``/``TMP``/
    ``TMPDIR``/``SQLITE_TMPDIR`` (``paths.py:56-64``). In-process that would redirect the temp
    directory for every later test in the same runner; a child contains it.
    """
    env = dict(os.environ)
    env["KAIZEN_REPO_ROOT"] = str(repo_root)
    return subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        cwd=str(REPO_ROOT),
        env=env,
    )


_POLICY_PROBE = """
import json
from kaizen_components import db, paths
from kaizen_components.fleet import sync
from kaizen_components.vector_funnel import SHARD_PRAGMAS

report = {}
conn = db.connect()
try:
    report["control_synchronous"] = conn.execute("PRAGMA synchronous").fetchone()[0]
    report["control_journal_mode"] = conn.execute("PRAGMA journal_mode").fetchone()[0]
    report["control_busy_timeout"] = conn.execute("PRAGMA busy_timeout").fetchone()[0]
finally:
    conn.close()

fleet = sync.open_connection(str(paths.FLEET_DB_PATH))
try:
    report["fleet_synchronous"] = fleet.execute("PRAGMA synchronous").fetchone()[0]
finally:
    fleet.close()

report["shard_pragmas"] = sorted(SHARD_PRAGMAS)
print(json.dumps(report))
"""


_DURABILITY_DRILL = """
from kaizen_components import db
from kaizen_components.db_retry import with_retry
from tests._crash_seams import kill_between_statements

probe = db.connect()
try:
    level = probe.execute("PRAGMA synchronous").fetchone()[0]
finally:
    probe.close()
if level != 2:
    raise SystemExit("control connection is not synchronous=FULL: %r" % (level,))


def insert(key):
    def op(conn, _attempt):
        conn.execute(
            "INSERT OR REPLACE INTO db_settings (key, value, updated_at) VALUES (?, ?, ?)",
            (key, "durability-drill", "2026-01-01T00:00:00+00:00"),
        )
    return op


with_retry(db.connect, insert("durability_acknowledged"))
print("ACKNOWLEDGED", flush=True)

reached = []


def killing_connect():
    conn = kill_between_statements(
        db.connect(), boundary="control-second-write", after=1, match="INSERT"
    )
    reached.append(conn.crash_boundary)
    return conn


try:
    with_retry(killing_connect, insert("durability_interrupted"))
except BaseException:
    if not reached or not reached[0].tripped:
        raise SystemExit("crash boundary was never reached; the drill proves nothing")
    print("CRASHED", flush=True)
    raise
raise SystemExit("the interruption fixture never fired")
"""


class ControlDurabilityPolicyTest(IsolatedDBTest):
    """The control connection selects synchronous=FULL; fleet.db and the shards are untouched.

    F-20 / R-05: the control database is the one store that cannot be rebuilt from anything else, so
    it pays the fsync-per-commit cost. fleet.db is disposable by design and re-bootstrappable from
    the hub ledger (``fleet/sync.py:8-11``); the vector shards are derived data rebuilt from source.
    """

    def _policy(self):
        proc = _engine_probe(self.root, _POLICY_PROBE)
        self.assertEqual(proc.returncode, 0, f"policy probe failed: {proc.stderr or proc.stdout}")
        return json.loads(proc.stdout)

    def test_control_connection_selects_synchronous_full(self):
        self.assertEqual(self._policy()["control_synchronous"], SYNCHRONOUS_FULL)

    def test_control_connection_keeps_wal_and_the_bounded_busy_timeout(self):
        report = self._policy()
        self.assertEqual(str(report["control_journal_mode"]).lower(), "wal")
        self.assertEqual(report["control_busy_timeout"], 5000)

    def test_fleet_db_stays_at_synchronous_normal(self):
        self.assertEqual(self._policy()["fleet_synchronous"], SYNCHRONOUS_NORMAL)

    def test_vector_shards_cannot_take_a_synchronous_pragma(self):
        # The shards set no `synchronous` at all, so they keep the driver default; the scope
        # obligation is that 2.5 leaves them alone and that no client can introduce one either.
        self.assertNotIn("synchronous", self._policy()["shard_pragmas"])
        source = (REPO_ROOT / "kaizen_components" / "vector_funnel.py").read_text(encoding="utf-8")
        self.assertNotIn("PRAGMA synchronous", source)


class ControlDurabilityDrillTest(IsolatedDBTest):
    """A control commit acknowledged under synchronous=FULL survives the interruption fixture.

    What this proves: the commit the engine acknowledged is readable from the file after the process
    died mid-write, the interrupted transaction left nothing behind, and the database is still
    structurally sound. What it does NOT prove, and cannot on any platform: survival of power loss
    or an OS crash. WAL + ``synchronous=NORMAL`` already survives a killed *process*, because the
    committed frames are in the page cache; FULL's extra guarantee is the fsync per commit, which no
    in-process fixture can revoke. The drill is the reachable half of the obligation, stated plainly
    rather than implied to be more (MOO-004).
    """

    def _db_path(self):
        return self.root / "AI" / "db" / "kaizen.db"

    def test_acknowledged_commit_survives_an_interrupted_follow_up_write(self):
        proc = _engine_probe(self.root, _DURABILITY_DRILL)
        self.assertIn("ACKNOWLEDGED", proc.stdout, proc.stderr)
        self.assertIn("CRASHED", proc.stdout, proc.stderr)
        self.assertNotEqual(proc.returncode, 0, "the drill process must not exit cleanly")
        self.assertIn("SimulatedCrash", proc.stderr, proc.stdout)
        # Reopened in a separate process, on a separate connection: the acknowledged write is there
        # and the interrupted one never landed.
        self.assertEqual(
            _query_rows(
                self._db_path(),
                "SELECT key FROM db_settings WHERE key LIKE 'durability%' ORDER BY key",
            ),
            [["durability_acknowledged"]],
        )
        self.assertEqual(_query_rows(self._db_path(), "PRAGMA integrity_check"), [["ok"]])


# --- K4 restore planning, cheap deterministic half (plan task 2.4a) ----------------------------

# The full R-04 drill matrix is owner-run in the `slow` lane, where a real interruption against a
# real filesystem race is worth its cost. What lives here is the half that is pure logic over
# fixture inputs, so `core` keeps catching incidental restore-logic regressions on every push --
# a change to path authority, database lifecycle, or funnel identity that breaks restore without
# anyone recognising it as recovery-touching (memo lines 467, 833).
#
# These are plain `unittest.TestCase` classes, deliberately NOT `IsolatedDBTest`: that base spawns
# the CLI as a subprocess per call (`tests/_harness.py`), and this task's contract is no daemon, no
# funnel, no subprocess. Each part builds its own throwaway workspace and drives the planner through
# `RestoreTargets`, which takes every root as an argument instead of reading `paths.DB_PATH`.


class RestorePlanDeterminismTest(RestorePlanDeterminismPart, unittest.TestCase):
    """`plan_sha256` is canonical, collapses every alias of one directory, and moves on any change."""


class RestorePlanPathRefusalTest(RestorePlanPathRefusalPart, unittest.TestCase):
    """Both untrusted path inputs -- the operator's argument and the backup's own shard rows."""


class RestorePlanHashAndSchemaRefusalTest(RestorePlanHashAndSchemaRefusalPart, unittest.TestCase):
    """Manifest hash, per-file hash, and schema-compatibility classification."""


# --- partitioned integrity report, descriptor contract (plan task 3.1) -------------------------


class IntegrityDomainMapTest(IntegrityDomainMapPart, unittest.TestCase):
    """Every invariant, reference pair, and gate site is mapped to one of the four declared domains."""


class StartupSafeScanTest(StartupSafeScanPart, unittest.TestCase):
    """The boot-path scan reaches no funnel it would have to start, and reports what it did not read."""


# --- restamp gates on the record plane only (plan task 3.2) ------------------------------------


class RestampRecordPlaneTest(RestampRecordPlanePart, IsolatedDBTest):
    """A dirty shard no longer vetoes the manifest repair; a record-plane fault still does."""


# --- K1 scan funnel ownership and authenticated shutdown (plan task 3.3) -----------------------


class ScanFunnelLifecycleTest(ScanFunnelLifecyclePart, unittest.TestCase):
    """An operator scan stops the funnel it alone started, proves it exited, and stops no other."""


# --- four-way schema-difference classification (plan task 3.9) ---------------------------------


class SchemaDifferenceTest(SchemaDifferencePart, IsolatedDBTest):
    """Applied, reported, failed closed, or reconciled -- one behaviour per ARC-067 class."""


# --- tool_version is provenance, not identity (plan task 4.1) ----------------------------------


class SchemaIdentityTest(SchemaIdentityPart, IsolatedDBTest):
    """A release bump shifts no manifest, and the input change it replaces reconciles by itself."""


# --- the Q12 status projection is a manifest-shifting deploy that denies no write (task 7.1) ----


class StatusProjectionManifestGateTest(StatusProjectionManifestGatePart, IsolatedDBTest):
    """The new control table lands through the ARC-067 additive path with no write-denied window."""


# --- the ARC-068 receipt table is the second manifest-shifting deploy of Stage 7 (task 7.3) -----


class ReceiptManifestGateTest(ReceiptManifestGatePart, IsolatedDBTest):
    """`session_request_receipts` lands additively, and its client_request_id is unique in the live DB."""
