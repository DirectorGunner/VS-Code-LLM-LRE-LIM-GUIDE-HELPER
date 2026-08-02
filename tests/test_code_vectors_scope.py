"""Tests for the bounded Q12 vector-build controls: --path scoping and --max-files.

Also composes the shard-write crash drills and converted-write coverage from
``tests/vector_atomicity_cases``, the paged shard-id enumeration proof from
``tests/paged_enumeration_cases``, the shard maintenance-watermark proof from
``tests/shard_watermark_cases``, the watermark-lag surface and no-denial proof from
``tests/watermark_lag_cases``, the ARC-063 no-start status routing proof from
``tests/no_start_status_cases``, the ``reconcile_derived()`` convergence sweep from
``tests/reconcile_derived_cases``, the D-02 vector-SQL boundary sweep plus the
``prepare_vector_build`` coverage from ``tests/vector_sql_boundary_cases``, the typed mutation
surface, precondition, and denial-vocabulary proofs from ``tests/typed_mutation_cases``, and the
funnel protocol version denial, per-endpoint zero-call-site proof, and protocol fuzz from
``tests/funnel_protocol_cases``, and the snapshot/swap file-lifecycle hardening from
``tests/swap_hardening_cases``, so they run in the core lane. They live in subpackages because
``tests/lane_manifest.py`` is a shared registry that validates at import, and a new root
``test_*.py`` module would have to be registered there.
"""

from __future__ import annotations

import os
import sqlite3
import unittest
from pathlib import Path

from kaizen_components.code_vectors.capacity import eligible_counts, scope_clause
from kaizen_components.code_vectors.generation import _scope_prefix
from kaizen_components.denials import KaizenDenied
from kaizen_components.code_vectors.shard_schema import _view_name
from tests.funnel_protocol_cases.protocol_fuzz import (
    FuzzFileIdentifierBoundTest,
    FuzzMismatchedProtocolTest,
    FuzzNoSqlTextReachesTheShardTest,
    FuzzNoUnboundedFilterTest,
    FuzzNoUnknownTableTest,
)
from tests.funnel_protocol_cases.version_denial import (
    FunnelProtocolClientTest,
    FunnelProtocolExemptionTest,
    FunnelProtocolGateOrderTest,
    FunnelProtocolVersionTest,
)
from tests.funnel_protocol_cases.zero_call_site import (
    RemovalCoherenceTest,
    RetiredClientSeamTest,
    RetiredFunnelEndpointTest,
    ZeroCallSiteDiscoveryTest,
)
from tests.no_start_status_cases.routing import (
    LiveShardReadIsStillTheWriterPathTest,
    NoStartStatusRoutingTest,
    ProjectedStatusBellRowTest,
    ProjectedStatusPayloadTest,
)
from tests.paged_enumeration_cases.frame_bound import PagedShardEnumerationTest
from tests.reconcile_derived_cases.sweep import (
    ReconcileDerivedActionTest,
    ReconcileDerivedBoundTest,
    ReconcileDerivedCrashSeamTest,
    ReconcileDerivedLegsTest,
)
from tests.shard_watermark_cases.watermark_schema import (
    ShardWatermarkReachabilityTest,
    WarmShardWatermarkTest,
)
from tests.typed_read_cases.enumeration_bound import GenerationPagedEnumerationTest
from tests.typed_read_cases.guard_coverage import ReadSchemaGuardCoverageTest
from tests.typed_read_cases.malformed_fields import (
    TypedReadBoundTest,
    TypedReadCorpusTest,
    TypedReadFieldTest,
    TypedReadSchemaVersionTest,
)
from tests.typed_read_cases.read_parity import (
    TypedBuildStateParityTest,
    TypedEvidenceReadParityTest,
    TypedFileStatusPageParityTest,
    TypedIntegrityFactParityTest,
    TypedProfileReadParityTest,
    TypedSelfSmokeParityTest,
    TypedStatusProjectionParityTest,
)
from tests.typed_read_cases.read_surface import TypedReadSurfaceTest
from tests.typed_read_cases.self_smoke_gate import (
    PromotionFloat64SmokeTest,
    PromotionSmokeAbstentionTest,
    PromotionSmokeGateTest,
)
from tests.typed_mutation_cases.mutation_parity import (
    TypedMutationParityTest,
    TypedMutationSurfaceTest,
)
from tests.typed_mutation_cases.precondition_denials import (
    TypedMutationFieldTest,
    TypedMutationPreconditionTest,
    TypedMutationVocabularyTest,
)
from tests.status_projection_cases.projection import (
    StatusProjectionFunnelIdentityTest,
    StatusProjectionNoStartTest,
    StatusProjectionRecordReadTest,
    StatusProjectionTableShapeTest,
    StatusProjectionWiringTest,
)
from tests.swap_hardening_cases.cutover_faults import (
    FileOperationParameterSchemaTest,
    RetiredResidueSweepTest,
    SnapshotIsVerifiedBeforeItIsNamedTest,
    SwapCutoverInterruptionTest,
    SwapReopenFailureTest,
    SwapReplacementFailureTest,
    SweepRunsBeforeTheShardIsOpenedTest,
)
from tests.swap_hardening_cases.residual_defects import (
    RecoveryRunsBeforeTheShardIsOpenedTest,
    ReopenNeverFabricatesAShardTest,
    ShardNamespaceIsReservedTest,
    SnapshotCertifiesOnlyBytesItWroteTest,
    TornCutoverIsResolvedNotMaskedTest,
)
from tests.vector_atomicity_cases.converted_writes import ConvertedShardWriteTest
from tests.vector_atomicity_cases.shard_write_atomicity import ShardWriteAtomicityDrills
from tests.vector_sql_boundary_cases.boundary import VectorSqlBoundaryTest
from tests.vector_sql_boundary_cases.prepare_build import PrepareVectorBuildTest
from tests.watermark_lag_cases.status_lag import (
    MaintenancePendingDenialAbsenceTest,
    WatermarkLagBellRowTest,
    WatermarkLagFunnelCostTest,
    WatermarkLagShardTest,
    WatermarkLagStatusTest,
)

__all__ = ["ConvertedShardWriteTest", "FileOperationParameterSchemaTest",
           "GenerationPagedEnumerationTest",
           "LiveShardReadIsStillTheWriterPathTest",
           "MaintenancePendingDenialAbsenceTest", "NoStartStatusRoutingTest",
           "PagedShardEnumerationTest", "PrepareVectorBuildTest",
           "ProjectedStatusBellRowTest", "ProjectedStatusPayloadTest",
           "PromotionSmokeAbstentionTest", "PromotionSmokeGateTest",
           "ReadSchemaGuardCoverageTest",
           "ReconcileDerivedActionTest", "ReconcileDerivedBoundTest",
           "ReconcileDerivedCrashSeamTest", "ReconcileDerivedLegsTest",
           "RecoveryRunsBeforeTheShardIsOpenedTest", "ReopenNeverFabricatesAShardTest",
           "RetiredResidueSweepTest", "ShardNamespaceIsReservedTest",
           "ShardWatermarkReachabilityTest",
           "ShardWriteAtomicityDrills", "SnapshotCertifiesOnlyBytesItWroteTest",
           "SnapshotIsVerifiedBeforeItIsNamedTest",
           "StatusProjectionFunnelIdentityTest",
           "StatusProjectionNoStartTest", "StatusProjectionRecordReadTest",
           "StatusProjectionTableShapeTest", "StatusProjectionWiringTest",
           "SwapCutoverInterruptionTest", "SwapReopenFailureTest",
           "SwapReplacementFailureTest", "SweepRunsBeforeTheShardIsOpenedTest",
           "TornCutoverIsResolvedNotMaskedTest",
           "TypedBuildStateParityTest", "TypedEvidenceReadParityTest",
           "TypedFileStatusPageParityTest", "TypedIntegrityFactParityTest",
           "TypedProfileReadParityTest", "TypedReadBoundTest", "TypedReadCorpusTest",
           "TypedReadFieldTest", "TypedReadSchemaVersionTest", "TypedReadSurfaceTest",
           "TypedSelfSmokeParityTest", "TypedStatusProjectionParityTest",
           "VectorSqlBoundaryTest",
           "WarmShardWatermarkTest", "WatermarkLagBellRowTest",
           "WatermarkLagFunnelCostTest", "WatermarkLagShardTest", "WatermarkLagStatusTest"]


def _inventory() -> sqlite3.Connection:
    """A minimal control-plane inventory: two subtrees, one file with only blank lines."""
    conn = sqlite3.connect(":memory:")
    conn.executescript(
        """
        CREATE TABLE verification_code_directories (directory_id INTEGER PRIMARY KEY, path TEXT);
        CREATE TABLE verification_code_files (
            file_id INTEGER PRIMARY KEY, directory_id INTEGER, filename TEXT, content_sha256 TEXT);
        CREATE TABLE verification_code_lines (
            line_id INTEGER PRIMARY KEY, file_id INTEGER, is_blank INTEGER);
        """
    )
    directories = [(1, "proj/alpha"), (2, "proj/alpha/deep"), (3, "proj/beta")]
    conn.executemany("INSERT INTO verification_code_directories VALUES (?,?)", directories)
    files = [(1, 1, "a.py"), (2, 1, "b.py"), (3, 2, "c.py"), (4, 3, "d.py"), (5, 1, "blank.py")]
    conn.executemany(
        "INSERT INTO verification_code_files VALUES (?,?,?,'sha')", files
    )
    lines: list[tuple[int, int, int]] = []
    counts = {1: 10, 2: 20, 3: 30, 4: 40}
    line_id = 1
    for file_id, count in counts.items():
        for _ in range(count):
            lines.append((line_id, file_id, 0))
            line_id += 1
    lines.append((line_id, 5, 1))
    conn.executemany("INSERT INTO verification_code_lines VALUES (?,?,?)", lines)
    return conn


class ScopeClauseTest(unittest.TestCase):
    def test_absent_prefix_selects_the_whole_corpus(self):
        for value in (None, "", "   ", "/"):
            with self.subTest(value=value):
                self.assertEqual(scope_clause(value), ("", ()))

    def test_windows_separators_and_trailing_slashes_normalize(self):
        expected = scope_clause("proj/alpha")
        for value in ("proj\\alpha", "proj/alpha/", "\\proj\\alpha\\"):
            with self.subTest(value=value):
                self.assertEqual(scope_clause(value), expected)

    def test_like_metacharacters_are_escaped_in_the_pattern(self):
        clause, params = scope_clause("proj/a_b%c")
        self.assertIn("ESCAPE", clause)
        self.assertEqual(params[0], "proj/a_b%c")
        self.assertEqual(params[1], "proj/a\\_b\\%c/%")


class EligibleCountsTest(unittest.TestCase):
    def setUp(self):
        self.conn = _inventory()
        self.addCleanup(self.conn.close)

    def test_unscoped_counts_cover_every_audited_file(self):
        self.assertEqual(eligible_counts(self.conn), (5, 4, 100))

    def test_directory_prefix_excludes_sibling_subtrees(self):
        self.assertEqual(eligible_counts(self.conn, path_prefix="proj/beta"), (1, 1, 40))

    def test_directory_prefix_includes_nested_directories(self):
        audited, files, lines = eligible_counts(self.conn, path_prefix="proj/alpha")
        self.assertEqual((audited, files), (4, 3))
        self.assertEqual(lines, 60)

    def test_exact_file_path_selects_one_file(self):
        self.assertEqual(eligible_counts(self.conn, path_prefix="proj/alpha/a.py"), (1, 1, 10))

    def test_max_files_truncates_in_deterministic_path_order(self):
        self.assertEqual(eligible_counts(self.conn, max_files=1), (5, 1, 10))
        self.assertEqual(eligible_counts(self.conn, max_files=2), (5, 2, 30))

    def test_max_files_skips_files_with_no_eligible_lines(self):
        # The subtree holds four audited files including blank.py, which contributes no vectors, so
        # a cap of two selects a.py and b.py -- the first two that actually carry work.
        self.assertEqual(eligible_counts(self.conn, path_prefix="proj/alpha", max_files=2), (4, 2, 30))

    def test_max_files_beyond_the_corpus_matches_the_unscoped_totals(self):
        self.assertEqual(eligible_counts(self.conn, max_files=999)[1:], eligible_counts(self.conn)[1:])

    def test_unmatched_prefix_yields_no_work(self):
        self.assertEqual(eligible_counts(self.conn, path_prefix="proj/missing"), (0, 0, 0))


class ScopePrefixTest(unittest.TestCase):
    def setUp(self):
        self.devroot = Path("D:/dev") if Path("D:/").exists() else Path("/dev")
        self.workspace = self.devroot / "agent-kaizen"

    def _resolve(self, raw: str | None) -> str | None:
        return _scope_prefix(self.workspace, self.devroot, raw)

    def test_absent_target_stays_unscoped(self):
        self.assertIsNone(self._resolve(None))
        self.assertIsNone(self._resolve("  "))

    def test_workspace_relative_target_gains_the_project_folder(self):
        self.assertEqual(self._resolve("kaizen_components/fleet"), "agent-kaizen/kaizen_components/fleet")

    def test_devroot_relative_target_is_not_double_prefixed(self):
        self.assertEqual(
            self._resolve("agent-kaizen/kaizen_components/fleet"),
            "agent-kaizen/kaizen_components/fleet",
        )

    def test_absolute_target_reduces_to_the_devroot_relative_form(self):
        absolute = str(self.workspace / "kaizen_components" / "fleet")
        self.assertEqual(self._resolve(absolute), "agent-kaizen/kaizen_components/fleet")

    def test_target_outside_devroot_is_denied(self):
        outside = str(self.devroot.parent / "elsewhere" / "tree")
        with self.assertRaises(KaizenDenied) as raised:
            self._resolve(outside)
        self.assertEqual(raised.exception.code, "DENIED_Q12_SCOPE_PATH")

    def _rooted_fixture(self) -> tuple[Path, Path]:
        """A DEVROOT anchored where a rooted, POSIX-shaped target actually resolves.

        ``Path("/x").resolve()`` anchors at ``/`` on POSIX and at the current drive on Windows, so
        anchoring the fixture at that same root makes a leading-separator target deterministic on
        either host. That is what lets the POSIX containment behaviour be observed on Windows: the
        two cases below reproduce the exact POSIX failures rather than asserting a platform result
        this host cannot run.
        """
        devroot = Path(os.sep).resolve() / "w2-scope-fixture"
        return devroot, devroot / "agent-kaizen"

    def test_rooted_target_is_read_as_rooted_before_any_stripping(self):
        """Stripping the leading separator first made ``is_absolute()`` answer False, and the target
        was then re-based under the workspace -- doubling the prefix instead of reducing it."""
        devroot, workspace = self._rooted_fixture()
        self.assertEqual(
            _scope_prefix(workspace, devroot, "/w2-scope-fixture/agent-kaizen/kaizen_components/fleet"),
            "agent-kaizen/kaizen_components/fleet",
        )

    def test_rooted_target_outside_devroot_is_denied_not_re_based_inside_it(self):
        """Containment: a rooted target outside DEVROOT must be refused, never silently rewritten
        into an in-DEVROOT prefix by the relative-path branch."""
        devroot, workspace = self._rooted_fixture()
        with self.assertRaises(KaizenDenied) as raised:
            _scope_prefix(workspace, devroot, "/w2-elsewhere/tree")
        self.assertEqual(raised.exception.code, "DENIED_Q12_SCOPE_PATH")


class IndexedChunkPagingTest(unittest.TestCase):
    """B3 must page the indexed set; one capped read would re-embed indexed chunks every run."""

    def _paged(self, total: int, cap: int = 5000) -> tuple[set[str], int]:
        """Answer ``vector/evidence-chunk-page`` from a synthetic table, counting requests.

        The fake sits at ``vector_store.request`` rather than at a client wrapper, so the wrapper's
        own cursor arithmetic and termination rule are under test rather than mocked away. The
        request's schema version is asserted here too: task 6.1 stamps it in exactly one place and a
        client that stopped sending it would be denied by a real funnel (ARC-064, P-01).
        """
        from kaizen_components import model_ops, vector_funnel, vector_store

        every = [f"chunk-{index:07d}" for index in range(total)]
        calls = 0

        def fake_request(corpus_id, op, args=None):
            nonlocal calls
            calls += 1
            args = args or {}
            self.assertEqual((corpus_id, op), ("evidence", "vector/evidence-chunk-page"))
            self.assertEqual(args["schema"], vector_funnel.READ_SCHEMA_VERSION)
            self.assertEqual(args["embedding_model"], "m")
            cursor = (args.get("after") or [""])[0]
            after = [value for value in every if value > cursor]
            rows = after[: min(int(args.get("limit") or cap), cap)]
            return {"status": "OK", "columns": list(vector_funnel.CHUNK_COLUMNS),
                    "chunks": [[value, "m", 4, "2026-01-01T00:00:00+00:00", 0] for value in rows]}

        original = vector_store.request
        vector_store.request = fake_request
        self.addCleanup(setattr, vector_store, "request", original)
        return model_ops._indexed_chunk_ids("m"), calls

    def test_empty_table_terminates_without_paging(self):
        found, calls = self._paged(0)
        self.assertEqual(found, set())
        self.assertEqual(calls, 1)

    def test_result_set_below_the_cap_reads_once_then_stops(self):
        found, calls = self._paged(10)
        self.assertEqual(len(found), 10)
        self.assertEqual(calls, 2)

    def test_result_set_beyond_the_cap_pages_to_the_true_end(self):
        found, calls = self._paged(12_001)
        self.assertEqual(len(found), 12_001)
        self.assertGreater(calls, 1)
        self.assertIn("chunk-0012000", found)


class ShardViewNameTest(unittest.TestCase):
    """pyturso 0.6.1 rejects CREATE VIEW IF NOT EXISTS, so existing views are skipped by name."""

    def test_view_statements_report_their_name(self):
        self.assertEqual(_view_name("CREATE VIEW IF NOT EXISTS v_alpha AS SELECT 1"), "v_alpha")
        self.assertEqual(_view_name("CREATE VIEW v_beta AS SELECT 1"), "v_beta")

    def test_leading_whitespace_and_newlines_are_tolerated(self):
        self.assertEqual(_view_name("\n    CREATE VIEW IF NOT EXISTS v_gamma\n    AS SELECT 1"), "v_gamma")

    def test_non_view_statements_report_nothing(self):
        for statement in (
            "CREATE TABLE IF NOT EXISTS t_alpha (id INTEGER)",
            "CREATE INDEX IF NOT EXISTS idx_alpha ON t_alpha(id)",
            "CREATE UNIQUE INDEX uq_alpha ON t_alpha(id)",
        ):
            with self.subTest(statement=statement):
                self.assertIsNone(_view_name(statement))


if __name__ == "__main__":
    unittest.main()
