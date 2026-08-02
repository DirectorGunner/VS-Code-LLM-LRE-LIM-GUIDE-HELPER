"""Per-operation parity for plan task 6.1's typed funnel reads (Stage 6 proof set, ARC-064).

Each test seeds a shard, runs the exact statement the migrated call site used to issue **directly on
the funnel's own connection**, and requires the typed op to return the same facts. Parity against the
old SQL is the only assertion that can catch a typed op that is merely plausible: a hand-written
expectation would be re-derived from the same reading of the schema that produced the op, so it
would agree with a wrong op just as readily as with a right one.

The old statements are reproduced here verbatim as constants rather than imported, because 6.1
removes them from the production modules. Pinning them here is what keeps the parity claim meaningful
after the call sites are gone.
"""

from __future__ import annotations

import unittest
from pathlib import Path

from kaizen_components import vector_funnel, vector_store
from kaizen_components.denials import KaizenDenied
from kaizen_components.vector_funnel import FUNNEL_PROTOCOL
from tests._fixture_isolation import (
    assert_no_violations,
    clear_violations,
    temp_test_root,
)
from tests.vector_atomicity_cases.support import (
    CORPUS_ID,
    EPOCH,
    InProcessFunnel,
    seed_payload,
    seed_profile,
)

EVIDENCE_CORPUS = "evidence"

# --- the statements 6.1 removes, pinned ---------------------------------------------------------

OLD_WARNING_SQL = (
    "SELECT code,state,scope,profile_id,expected_vector_count,committed_vector_count,"
    "required_free_bytes,available_free_bytes,projected_remaining_bytes,lease_expires_at,checked_at "
    "FROM code_vector_warning_view ORDER BY "
    "CASE state WHEN 'blocked' THEN 0 ELSE 1 END,code,scope,COALESCE(profile_id,'') LIMIT ?"
)
OLD_BUILD_SQL = (
    "SELECT b.state,b.is_building,b.file_profile_id,b.line_profile_id,b.fenced_inventory_revision,"
    "b.expected_vector_count,b.committed_vector_count,b.lease_expires_at,b.last_error_code,b.updated_at,"
    "m.last_applied_inventory_revision "
    "FROM code_vector_build_status_view AS b "
    "LEFT JOIN code_vector_maintenance_state AS m ON m.state_id=1"
)
OLD_CONTROL_SQL = (
    "SELECT state,lease_token,lease_expires_at,file_profile_key,line_profile_key "
    "FROM code_vector_build_control WHERE control_id=1"
)
OLD_CALIBRATION_SQL = (
    "SELECT local_sample_vector_count,local_allocated_page_bytes,local_peak_transient_bytes "
    "FROM code_vector_storage_calibration WHERE storage_layout_id=?"
)
OLD_PROFILE_BY_ID_SQL = (
    "SELECT profile_key,state,profile_sha256 FROM code_vector_file_profiles WHERE profile_id=?"
)
OLD_NEXT_KEY_SQL = "SELECT COALESCE(MAX(profile_key),0)+1 FROM code_vector_file_profiles"
OLD_PAYLOAD_COUNT_SQL = "SELECT COUNT(*) FROM code_vector_file_f32 WHERE profile_key=?"
OLD_ACTIVE_COUNT_SQL = "SELECT COUNT(*) FROM code_vector_file_profiles WHERE state='active'"
OLD_STATUS_PAGE_SQL = (
    "SELECT profile_key,file_id,source_sha256 FROM code_vector_file_status "
    "WHERE profile_key>? OR (profile_key=? AND file_id>?) "
    "ORDER BY profile_key,file_id LIMIT ?"
)
OLD_BLOCKED_FILE_SQL = (
    "SELECT DISTINCT file_id FROM code_vector_file_status "
    "WHERE profile_key=? AND state IN "
    "('ineligible_empty','blocked_context','blocked_resource','failed')"
)
OLD_NATIVE_SHAPE_SQL = (
    "SELECT v.profile_key,v.file_id,p.profile_id,p.storage_type,p.dimensions,length(v.vector) "
    "FROM code_vector_file_f32 v JOIN code_vector_file_profiles p ON p.profile_key=v.profile_key "
    "WHERE p.storage_type<>? OR length(v.vector)<>p.dimensions*?"
)
OLD_PAYLOAD_WITHOUT_STATUS_SQL = (
    "SELECT v.profile_key,v.file_id FROM code_vector_file_f32 v "
    "LEFT JOIN code_vector_file_status s "
    "ON s.profile_key=v.profile_key AND s.file_id=v.file_id WHERE s.file_id IS NULL"
)
# The shard-answerable half of K1's file-status leg. The statement it replaces
# (``efd3e687:code_line_audit_integrity.py:110``) also carried an ``owner`` and a ``source`` case
# joining ``verification_code_files``, which lives on the CONTROL plane and cannot be reached from a
# shard connection; those two legs moved rather than disappeared. What is pinned here is every
# condition the old statement asked of the shard, unchanged.
OLD_FILE_STATUS_SHAPE_SQL = (
    "SELECT s.profile_key,s.file_id,s.state,"
    "CASE WHEN p.profile_key IS NULL THEN 'profile' "
    "WHEN s.state='ready' AND ((p.storage_type='float32' AND v32.file_id IS NULL) "
    "OR (p.storage_type='float64' AND v64.file_id IS NULL) "
    "OR p.storage_type NOT IN ('float32','float64')) THEN 'ready_without_payload' "
    "WHEN s.state<>'ready' AND (v32.file_id IS NOT NULL OR v64.file_id IS NOT NULL) "
    "THEN 'payload_for_nonready' END "
    "FROM code_vector_file_status s "
    "LEFT JOIN code_vector_file_profiles p ON p.profile_key=s.profile_key "
    "LEFT JOIN code_vector_file_f32 v32 ON v32.profile_key=s.profile_key AND v32.file_id=s.file_id "
    "LEFT JOIN code_vector_file_f64 v64 ON v64.profile_key=s.profile_key AND v64.file_id=s.file_id "
    "WHERE p.profile_key IS NULL "
    "OR (s.state='ready' AND ((p.storage_type='float32' AND v32.file_id IS NULL) "
    "OR (p.storage_type='float64' AND v64.file_id IS NULL) "
    "OR p.storage_type NOT IN ('float32','float64'))) "
    "OR (s.state<>'ready' AND (v32.file_id IS NOT NULL OR v64.file_id IS NOT NULL))"
)
# ``efd3e687:code_line_audit_promotion.py:93``, verbatim except for the table rename this module
# already applies to every other pin: the promotion smoke was a self-distance on one sampled row.
OLD_SELF_SMOKE_SQL = (
    "SELECT file_id,vector_distance_cos(vector,vector) FROM code_vector_file_f32 "
    "WHERE profile_key=? LIMIT 1"
)
OLD_INDEXED_CHUNKS_SQL = (
    "SELECT chunk_id,embedding_model,dim,embedding,created_at,is_test FROM chunk_embeddings "
    "WHERE embedding_model = ? AND chunk_id > ? ORDER BY chunk_id LIMIT ?"
)
OLD_CHUNK_BY_ID_SQL = (
    "SELECT chunk_id,embedding_model,dim,embedding,created_at,is_test FROM chunk_embeddings "
    "WHERE chunk_id = ? LIMIT ?"
)


def _seed_calibration(funnel: InProcessFunnel, layout: str = "qwen-f32-4096-v1") -> None:
    funnel.execute(
        "INSERT OR REPLACE INTO code_vector_storage_calibration "
        "(storage_layout_id,storage_type,dimensions,raw_bytes_per_vector,baseline_sample_vector_count,"
        "baseline_allocated_page_bytes,baseline_peak_transient_bytes,local_sample_vector_count,"
        "local_allocated_page_bytes,local_peak_transient_bytes,calibration_version,last_checked) "
        "VALUES (?,'float32',4096,16384,10000,200000000,3000000000,7,11,13,1,?)",
        (layout, EPOCH),
    )


def _seed_capacity(funnel: InProcessFunnel, layout: str = "qwen-f32-4096-v1") -> None:
    funnel.execute(
        "INSERT OR REPLACE INTO code_vector_capacity_projection "
        "(storage_layout_id,file_profile_key,line_profile_key,inventory_revision,projection_sha256,"
        "audited_file_count,eligible_file_vector_count,eligible_line_vector_count,eligible_vector_count,"
        "committed_target_vector_count,remaining_vector_count,effective_bytes_per_vector,"
        "projected_persistent_bytes,projected_remaining_payload_bytes,reusable_page_bytes,"
        "projected_filesystem_growth_bytes,peak_transient_bytes,required_free_bytes,"
        "available_free_bytes,projected_remaining_bytes,calculation_source,state,approval_kind,"
        "confirmed_projection_sha256,confirmed_at,last_checked) "
        "VALUES (?,1,1,1,?,2,1,1,2,1,1,20,40,20,0,20,5,25,1000,975,'shipped_baseline','ready',"
        "NULL,NULL,NULL,?)",
        (layout, "e" * 64, EPOCH),
    )


def _seed_file_status(funnel: InProcessFunnel, profile_key: int, file_id: int,
                      state: str = "ready", sha: str | None = None) -> None:
    funnel.execute(
        "INSERT OR REPLACE INTO code_vector_file_status "
        "(profile_key,file_id,source_sha256,token_count,context_limit,state,reason_code,last_checked) "
        "VALUES (?,?,?,4,32768,?,?,?)",
        (profile_key, file_id, sha or f"{file_id:064d}", state,
         None if state in {"pending", "ready", "ineligible_empty"} else "REASON", EPOCH),
    )


class _ShardFixture(unittest.TestCase):
    """A code-corpus shard with one profile pair, payload, status rows, and singletons."""

    def setUp(self) -> None:
        clear_violations()
        self.addCleanup(assert_no_violations)
        root = temp_test_root("kaizen-typed-read-")
        self.root = root.__enter__()
        self.addCleanup(root.__exit__, None, None, None)
        self.funnel = InProcessFunnel(self.root)
        self.addCleanup(self.funnel.close)
        for scope in ("file", "line"):
            seed_profile(self.funnel, scope, 1, "active",
                         profile_sha256=("a" if scope == "file" else "b") * 64,
                         expected=2, committed=2, activated=True)
            seed_profile(self.funnel, scope, 2, "ready",
                         profile_sha256=("c" if scope == "file" else "d") * 64,
                         expected=1, committed=1)
            for owner in (1, 2):
                seed_payload(self.funnel, scope, 1, owner)
            seed_payload(self.funnel, scope, 2, 1)
        for profile_key, file_id, state in ((1, 1, "ready"), (1, 2, "blocked_context"),
                                            (2, 1, "ready")):
            _seed_file_status(self.funnel, profile_key, file_id, state)
        _seed_calibration(self.funnel)
        _seed_capacity(self.funnel)
        self.funnel.execute(
            "UPDATE code_vector_maintenance_state SET last_applied_inventory_revision=?,updated_at=? "
            "WHERE state_id=1",
            (5, EPOCH),
        )


class TypedStatusProjectionParityTest(_ShardFixture):
    """``vector/status-projection`` answers warnings + build row + watermark in ONE round trip."""

    def test_it_matches_the_two_statements_status_read_used_to_issue(self) -> None:
        expected_warnings = [list(row) for row in self.funnel.rows(OLD_WARNING_SQL, (16,))]
        expected_build = self.funnel.rows(OLD_BUILD_SQL)[0]
        with self.funnel.wired():
            answer = vector_store.status_projection(CORPUS_ID, limit=16)
        self.assertEqual(answer["warnings"], expected_warnings)
        self.assertEqual(answer["build"], list(expected_build[:10]))
        self.assertEqual(answer["applied_revision"], int(expected_build[10]))

    def test_it_costs_exactly_one_funnel_request(self) -> None:
        """ARC-063: a status read must not prolong a funnel more than the one trip it already costs."""
        calls: list[str] = []
        original = self.funnel.service.handle

        def counting(request: dict[str, object]) -> dict[str, object]:
            calls.append(str(request.get("op")))
            return original(request)

        self.funnel.service.handle = counting  # type: ignore[method-assign]
        with self.funnel.wired():
            vector_store.status_projection(CORPUS_ID, limit=16)
        self.assertEqual(calls, ["vector/status-projection"])


class TypedBuildStateParityTest(_ShardFixture):
    """``vector/build-state`` answers the build-control singleton, watermark, and calibration row."""

    def test_the_control_row_matches_the_statement_prepare_vector_build_used(self) -> None:
        expected = self.funnel.rows(OLD_CONTROL_SQL)
        with self.funnel.wired():
            answer = vector_store.build_state(CORPUS_ID, storage_layout_id="qwen-f32-4096-v1")
        control = answer["control"]
        if not expected:
            self.assertIsNone(control)
            return
        row = expected[0]
        self.assertEqual(
            (control["state"], control["lease_token"], control["lease_expires_at"],
             control["file_profile_key"], control["line_profile_key"]),
            tuple(row),
        )

    def test_the_calibration_row_matches_the_three_local_samples_capacity_reads(self) -> None:
        expected = self.funnel.rows(OLD_CALIBRATION_SQL, ("qwen-f32-4096-v1",))[0]
        with self.funnel.wired():
            answer = vector_store.build_state(CORPUS_ID, storage_layout_id="qwen-f32-4096-v1")
        calibration = answer["calibration"]
        self.assertEqual(
            (calibration["local_sample_vector_count"], calibration["local_allocated_page_bytes"],
             calibration["local_peak_transient_bytes"]),
            tuple(expected),
        )

    def test_an_absent_calibration_layout_is_none_rather_than_an_error(self) -> None:
        with self.funnel.wired():
            answer = vector_store.build_state(CORPUS_ID, storage_layout_id="no-such-layout")
        self.assertIsNone(answer["calibration"])

    def test_the_watermark_matches_the_table_read_shard_watermark_used(self) -> None:
        with self.funnel.wired():
            answer = vector_store.build_state(CORPUS_ID)
        self.assertEqual(answer["applied_revision"], 5)


class TypedProfileReadParityTest(_ShardFixture):
    """``vector/profile-read`` replaces every profile lookup, the payload count, and the next key."""

    def test_a_profile_id_lookup_matches_the_profile_plan_statement(self) -> None:
        profile_id = str(self.funnel.value("SELECT profile_id FROM code_vector_file_profiles WHERE profile_key=1"))
        expected = self.funnel.rows(OLD_PROFILE_BY_ID_SQL, (profile_id,))[0]
        with self.funnel.wired():
            answer = vector_store.profile_read(CORPUS_ID, scope="file", profile_id=profile_id)
        rows = answer["profiles"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(
            (rows[0]["profile_key"], rows[0]["state"], rows[0]["profile_sha256"]), tuple(expected))

    def test_the_payload_count_matches_the_per_profile_count_statement(self) -> None:
        expected = {key: int(self.funnel.value(OLD_PAYLOAD_COUNT_SQL, (key,))) for key in (1, 2)}
        with self.funnel.wired():
            answer = vector_store.profile_read(CORPUS_ID, scope="file")
        self.assertEqual({row["profile_key"]: row["payload_rows"] for row in answer["profiles"]},
                         expected)

    def test_the_next_profile_key_matches_the_max_plus_one_statement(self) -> None:
        expected = int(self.funnel.value(OLD_NEXT_KEY_SQL))
        with self.funnel.wired():
            answer = vector_store.profile_read(CORPUS_ID, scope="file", state="active")
        self.assertEqual(answer["next_profile_key"], expected)

    def test_the_state_filter_matches_the_active_count_statement(self) -> None:
        expected = int(self.funnel.value(OLD_ACTIVE_COUNT_SQL))
        with self.funnel.wired():
            answer = vector_store.profile_read(CORPUS_ID, scope="file", state="active")
        self.assertEqual(len(answer["profiles"]), expected)

    def test_every_declared_profile_column_is_returned(self) -> None:
        """A missing column would surface as a KeyError at a migrated call site, not as bad data."""
        with self.funnel.wired():
            answer = vector_store.profile_read(CORPUS_ID, scope="line")
        for name in vector_funnel.PROFILE_COLUMNS:
            self.assertIn(name, answer["profiles"][0])


class TypedFileStatusPageParityTest(_ShardFixture):
    """``vector/file-status-page`` replaces the hand-rolled keyset loop and the blocked-id read."""

    def test_a_full_walk_matches_the_hand_rolled_keyset_page(self) -> None:
        expected = [tuple(row[:3]) for row in self.funnel.rows(OLD_STATUS_PAGE_SQL, (0, 0, 0, 4096))]
        with self.funnel.wired():
            walked = [
                (row["profile_key"], row["file_id"], row["source_sha256"])
                for page in vector_store.iter_file_status_pages(CORPUS_ID)
                for row in page
            ]
        self.assertEqual(walked, expected)

    def test_the_state_filter_matches_the_blocked_file_id_statement(self) -> None:
        expected = {int(row[0]) for row in self.funnel.rows(OLD_BLOCKED_FILE_SQL, (1,))}
        with self.funnel.wired():
            observed = {
                row["file_id"]
                for page in vector_store.iter_file_status_pages(
                    CORPUS_ID, profile_key=1,
                    states=("ineligible_empty", "blocked_context", "blocked_resource", "failed"))
                for row in page
            }
        self.assertEqual(observed, expected)

    def test_paging_with_a_page_size_of_one_yields_the_same_rows_in_the_same_order(self) -> None:
        """The keyset carries both key columns, so a boundary inside one file's profiles is safe."""
        with self.funnel.wired():
            whole = [row for page in vector_store.iter_file_status_pages(CORPUS_ID) for row in page]
            split = [row for page in vector_store.iter_file_status_pages(CORPUS_ID, page_size=1)
                     for row in page]
        self.assertEqual(split, whole)


class TypedIntegrityFactParityTest(_ShardFixture):
    """``vector/integrity-facts`` replaces the K1 vector-plane enumerations, and pages them."""

    def test_the_typed_payload_leg_matches_its_join(self) -> None:
        self.funnel.execute(
            "UPDATE code_vector_file_profiles SET dimensions=8 WHERE profile_key=2")
        expected = [tuple(row) for row in self.funnel.rows(OLD_NATIVE_SHAPE_SQL, ("float32", 4))]
        with self.funnel.wired():
            observed = [
                tuple(row.values())
                for page in vector_store.iter_integrity_facts(
                    CORPUS_ID, fact="typed_payload_shape", scope="file", storage="float32")
                for row in page
            ]
        self.assertEqual(observed, expected)

    def test_the_payload_without_status_leg_matches_its_anti_join(self) -> None:
        """The orphan is seeded HERE because the shared fixture has none, and a leg with nothing to
        find asserts ``[] == []``: an anti-join blinded so it can never return a row passed this test
        and the whole core lane with it. The non-vacuity assertion below is what keeps the parity
        claim about the leg rather than about the emptiness of the fixture.
        """
        seed_payload(self.funnel, "file", 2, 9)  # payload with no code_vector_file_status row
        expected = [tuple(row) for row in self.funnel.rows(OLD_PAYLOAD_WITHOUT_STATUS_SQL)]
        self.assertEqual(expected, [(2, 9)], "the fixture must give the anti-join a row to find")
        with self.funnel.wired():
            observed = [
                (row["profile_key"], row["file_id"])
                for page in vector_store.iter_integrity_facts(
                    CORPUS_ID, fact="payload_without_status", scope="file", storage="float32")
                for row in page
            ]
        self.assertEqual(observed, expected)

    def test_the_capacity_leg_returns_the_arithmetic_columns_k1_checks(self) -> None:
        with self.funnel.wired():
            rows = [row for page in vector_store.iter_integrity_facts(
                CORPUS_ID, fact="capacity_projection") for row in page]
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(
            int(row["eligible_vector_count"]),
            int(row["eligible_file_vector_count"]) + int(row["eligible_line_vector_count"]))

    def test_the_file_status_leg_matches_the_k1_statement_on_all_three_conditions(self) -> None:
        """A whole-versus-split comparison agrees with itself on an empty leg, so it cannot be the
        only test this leg has: blinded so it never returns a row, it stayed green. Each of the
        three violations the old statement could report is seeded, so the parity is asserted against
        rows rather than against nothing.
        """
        _seed_file_status(self.funnel, 7, 1, "ready")     # no profile row at all -> 'profile'
        _seed_file_status(self.funnel, 2, 5, "ready")     # ready, no payload -> 'ready_without_payload'
        expected = [tuple(row) for row in self.funnel.rows(OLD_FILE_STATUS_SHAPE_SQL)]
        self.assertEqual(
            sorted(expected),
            [(1, 2, "blocked_context", "payload_for_nonready"),
             (2, 5, "ready", "ready_without_payload"),
             (7, 1, "ready", "profile")],
        )
        with self.funnel.wired():
            observed = [
                (row["profile_key"], row["file_id"], row["state"], row["error"])
                for page in vector_store.iter_integrity_facts(
                    CORPUS_ID, fact="file_status_shape")
                for row in page
            ]
        self.assertEqual(sorted(observed), sorted(expected))
        self.assertEqual(observed, sorted(observed), "the leg is served in keyset order")

    def test_a_page_size_of_one_walks_the_whole_leg(self) -> None:
        _seed_file_status(self.funnel, 7, 1, "ready")
        _seed_file_status(self.funnel, 2, 5, "ready")
        with self.funnel.wired():
            whole = [row for page in vector_store.iter_integrity_facts(
                CORPUS_ID, fact="file_status_shape") for row in page]
            split = [row for page in vector_store.iter_integrity_facts(
                CORPUS_ID, fact="file_status_shape", page_size=1) for row in page]
        self.assertEqual(len(whole), 3, "a paging test over an empty leg proves nothing")
        self.assertEqual(split, whole)


class TypedSelfSmokeParityTest(_ShardFixture):
    """``vector/self-smoke`` replaces the promotion smoke's own self-distance statement.

    The op had no test of any kind: stubbed to answer ``{"owner_id": None, "self_distance": None}``
    for every profile — which is a smoke gate that can never detect anything — the whole core lane
    stayed green. Every assertion here drives the real handler, because the one site that touched
    this op mocked the client wrapper and so asserted nothing about the handler's contract.
    """

    def test_the_sample_matches_the_statement_the_promotion_smoke_used_to_issue(self) -> None:
        expected = self.funnel.rows(OLD_SELF_SMOKE_SQL, (1,))[0]
        with self.funnel.wired():
            answer = vector_store.self_smoke(
                CORPUS_ID, scope="file", profile_key=1, storage="float32",
            )
        self.assertEqual(answer["owner_id"], int(expected[0]))
        self.assertAlmostEqual(float(answer["self_distance"]), float(expected[1]), places=12)

    def test_a_healthy_payload_samples_a_real_row_at_zero_distance(self) -> None:
        """Both halves matter. A distance near zero with no ``owner_id`` is not a passing gate — it
        is a gate that sampled nothing, which is exactly what the blinded op returns.
        """
        with self.funnel.wired():
            answer = vector_store.self_smoke(
                CORPUS_ID, scope="file", profile_key=1, storage="float32",
            )
        self.assertIn(answer["owner_id"], (1, 2))
        self.assertIsNotNone(answer["self_distance"])
        self.assertLessEqual(abs(float(answer["self_distance"])), 1e-5)

    def test_the_line_scope_samples_the_line_table_rather_than_the_file_table(self) -> None:
        self.funnel.execute("DELETE FROM code_vector_line_f32 WHERE profile_key=2")
        seed_payload(self.funnel, "line", 2, 44)
        with self.funnel.wired():
            answer = vector_store.self_smoke(
                CORPUS_ID, scope="line", profile_key=2, storage="float32",
            )
        self.assertEqual(answer["owner_id"], 44)

    def test_a_profile_with_no_payload_answers_none_rather_than_a_number(self) -> None:
        """The documented shape, asserted so the caller's own guard has something to stand on."""
        with self.funnel.wired():
            answer = vector_store.self_smoke(
                CORPUS_ID, scope="file", profile_key=99, storage="float32",
            )
        self.assertIsNone(answer["owner_id"])
        self.assertIsNone(answer["self_distance"])

    def test_an_undecodable_payload_is_an_error_rather_than_a_number(self) -> None:
        """Measured, not assumed: ``vector_distance_cos`` raises on a blob it cannot decode
        (``Conversion error: unknown vector type``), and the funnel turns that into ``ERROR``, which
        ``_ok`` raises at the client. A truncated blob, by contrast, still self-distances at ~0 —
        so an undecodable payload is the one corruption this gate can actually see, and the reply
        must not be a benign number.
        """
        self.funnel.execute(
            "INSERT INTO code_vector_file_f32 (profile_key,file_id,vector) VALUES (3,1,?)",
            (b"not a vector at all",),
        )
        answer = self.funnel.service.handle({
            "op": "vector/self-smoke", "protocol": FUNNEL_PROTOCOL,
            "args": {"schema": vector_funnel.READ_SCHEMA_VERSION,
                     "scope": "file", "storage": "float32", "profile_key": 3},
        })
        self.assertEqual(answer["status"], "ERROR", answer)
        with self.funnel.wired():
            with self.assertRaises(KaizenDenied):
                vector_store.self_smoke(
                    CORPUS_ID, scope="file", profile_key=3, storage="float32",
                )


class TypedEvidenceReadParityTest(unittest.TestCase):
    """The evidence corpus's two typed reads: enumeration by model, and lookup by id set."""

    def setUp(self) -> None:
        clear_violations()
        self.addCleanup(assert_no_violations)
        root = temp_test_root("kaizen-typed-evidence-")
        self.root = root.__enter__()
        self.addCleanup(root.__exit__, None, None, None)
        from kaizen_components.vector_funnel import FunnelService
        from tests._fixture_isolation import guard_path

        self.path = guard_path(Path(self.root) / "evidence.db", test_root=self.root)
        self.service = FunnelService(EVIDENCE_CORPUS, "evidence", self.path)
        self.addCleanup(self.service.close)
        for index, model in enumerate(("model-a", "model-b")):
            for chunk in range(3):
                self.service.conn.execute(
                    "INSERT INTO chunk_embeddings "
                    "(chunk_id,embedding_model,dim,embedding,created_at,is_test) VALUES (?,?,?,?,?,?)",
                    (f"chunk-{chunk}", model, 4, bytes([index, chunk, 0, 0]), EPOCH, 0),
                )

    def _wired(self):
        from unittest import mock

        def request(corpus_id: str, op: str, args: dict[str, object] | None = None) -> dict[str, object]:
            return self.service.handle({"op": op, "args": args or {}, "protocol": FUNNEL_PROTOCOL})

        return mock.patch.object(vector_store, "request", request)

    def rows(self, sql: str, params: tuple[object, ...] = ()) -> list[tuple[object, ...]]:
        return [tuple(row) for row in self.service.conn.execute(sql, params).fetchall()]

    def test_the_model_page_matches_the_order_by_smuggled_into_the_old_where(self) -> None:
        expected = [row[0] for row in self.rows(OLD_INDEXED_CHUNKS_SQL, ("model-a", "", 5000))]
        with self._wired():
            observed = [
                row["chunk_id"]
                for page in vector_store.iter_evidence_chunk_pages(
                    EVIDENCE_CORPUS, embedding_model="model-a")
                for row in page
            ]
        self.assertEqual(observed, expected)

    def test_the_unfiltered_page_walks_every_model_rather_than_truncating_at_five_thousand(self) -> None:
        with self._wired():
            observed = [
                (row["embedding_model"], row["chunk_id"])
                for page in vector_store.iter_evidence_chunk_pages(EVIDENCE_CORPUS)
                for row in page
            ]
        self.assertEqual(observed, sorted(observed))
        self.assertEqual(len(observed), 6)

    def test_a_page_size_of_one_walks_the_whole_table_across_the_model_boundary(self) -> None:
        with self._wired():
            whole = [row for page in vector_store.iter_evidence_chunk_pages(EVIDENCE_CORPUS)
                     for row in page]
            split = [row for page in vector_store.iter_evidence_chunk_pages(
                EVIDENCE_CORPUS, page_size=1) for row in page]
        self.assertEqual(split, whole)

    def test_the_id_set_lookup_matches_the_interpolated_in_clause(self) -> None:
        expected = sorted(
            (str(row[0]), str(row[1]), int(row[2]))
            for chunk_id in ("chunk-0", "chunk-2")
            for row in self.rows(OLD_CHUNK_BY_ID_SQL, (chunk_id, 64))
        )
        with self._wired():
            observed = sorted(
                (row["chunk_id"], row["embedding_model"], int(row["dim"]))
                for row in vector_store.evidence_chunks(EVIDENCE_CORPUS, ["chunk-0", "chunk-2"])
            )
        self.assertEqual(observed, expected)

    def test_embeddings_are_returned_as_bytes_only_when_asked_for(self) -> None:
        with self._wired():
            without = vector_store.evidence_chunks(EVIDENCE_CORPUS, ["chunk-0"])
            with_vectors = vector_store.evidence_chunks(
                EVIDENCE_CORPUS, ["chunk-0"], include_embedding=True)
        self.assertNotIn("embedding", without[0])
        self.assertIsInstance(with_vectors[0]["embedding"], bytes)

    def test_an_id_set_larger_than_one_request_is_split_rather_than_refused(self) -> None:
        """ARC-064 bounds the REQUEST too, so the client batches instead of building one huge frame."""
        ids = [f"chunk-{index}" for index in range(vector_funnel.CHUNK_ID_REQUEST_ROWS + 5)]
        with self._wired():
            found = vector_store.evidence_chunks(EVIDENCE_CORPUS, ids)
        self.assertEqual({row["chunk_id"] for row in found}, {"chunk-0", "chunk-1", "chunk-2"})
