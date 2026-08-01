"""The read-only ``integrity/recheck`` loopback op: explicit mode, atomic cache replacement.

Three properties are load-bearing and each is proved separately here.

**The mode is explicit.** ``integrity_scan`` already refuses an unknown mode (``queries_and_integrity.py:96``),
but a handler that defaults a missing ``mode`` to either value would silently pick a branch the caller
never asked for -- ``operator-full`` reaches the corpus shard, ``startup-safe`` deliberately does not.
So an absent or unrecognised mode is a denial here, before the scan, and the scan does not run.

**A failed recheck replaces stale readiness.** The natural bug is an ``except`` block that logs and
leaves the previous cache in place, so a daemon that could no longer evaluate integrity would keep
serving the last green answer. Both failure shapes are covered: a scan that raises, and a scan that
succeeds while reporting violations.

**Replacement is atomic.** One assignment of a snapshot that was built complete, under the cache lock,
so a concurrent status reader observes either the whole previous recheck or the whole new one. The
deterministic proof is that a snapshot handed out earlier is unchanged by a later recheck; the stress
proof is that a reader thread never sees a snapshot whose domain stamps disagree with its own header.
"""

from __future__ import annotations

import hashlib
import sqlite3
import threading
import unittest
from unittest import mock

from kaizen_components import agent_runs, db, vector_store
from kaizen_components.database_lifecycle import integrity_report
from kaizen_components.orchestration.supervisor import Supervisor
from tests._fixture_isolation import control_db_fixture, temp_test_root

RECHECK_OP = "integrity/recheck"


def _clean(name: str) -> dict[str, object]:
    return {"invariant": name, "violations": 0, "sample": []}


def _report(
    *,
    invariants: tuple[dict[str, object], ...] = (),
    relationships: tuple[dict[str, object], ...] = (),
    mode: str = "startup-safe",
    evaluated_at: str | None = None,
    derived: dict[str, object] | None = None,
) -> dict[str, object]:
    """Assemble a report the way ``integrity_scan`` does, through the real partition.

    Built through ``integrity_report.partition`` rather than hand-written for the same reason
    ``tests/test_model_io._gate_report`` is: a hand-written domain block keeps passing after the
    partition it is meant to stand in for has drifted away from it.
    """

    orphans = sum(int(item.get("orphans") or 0) for item in relationships)
    violations = sum(int(item.get("violations") or 0) for item in invariants)
    report: dict[str, object] = {
        "ok": orphans == 0 and violations == 0,
        "total_orphans": orphans,
        "relationships_checked": len(relationships),
        "orphaned_relationships": [item for item in relationships if item.get("orphans")],
        "invariants": [item for item in invariants if item.get("violations")],
        "invariants_checked": list(invariants),
        "total_invariant_violations": violations,
        "funnel_lifecycle": {
            "corpus_id": "code-vectors", "starts": [], "started": False, "shutdown": "none",
        },
    }
    report.update(integrity_report.partition(
        relationships=list(relationships), invariants=list(invariants), mode=mode,
        derived=derived, evaluated_at=evaluated_at,
    ))
    return report


_CLEAN_INVARIANTS = (
    _clean("parent_completed_with_live_children"),
    _clean("model_io_integrity"),
    _clean("provider_io_exact_append_only"),
    _clean("verification_code_singletons"),
)

_VIOLATING_INVARIANTS = (
    _clean("parent_completed_with_live_children"),
    {"invariant": "model_io_integrity", "violations": 3,
     "sample": [{"model_io_id": "leaky-model-io-id"}]},
    {"invariant": "provider_io_exact_append_only", "violations": 7,
     "sample": [{"provider_io_id": "leaky-provider-io-id"}]},
)


class _ShardPath:
    """Stands in for the resolved shard path; no file is created.

    Importing ``kaizen_components`` redirects the process temp roots into the runtime plane, so a
    real temporary file here would be a live-plane write (the same reason
    ``tests/integrity_cases/startup_safe.py`` carries this stand-in).
    """

    def __init__(self, exists: bool) -> None:
        self._exists = exists

    def exists(self) -> bool:
        return self._exists


class _RecordingLog:
    def __init__(self) -> None:
        self.lines: list[str] = []

    def __call__(self, message: str) -> None:
        self.lines.append(message)


class _ReadOnlyConn:
    """A real sqlite3 connection that refuses every statement that is not a read.

    Statement-level rather than file-level: a WAL read legitimately touches ``-wal``/``-shm``
    sidecars, so "the files did not change" is not a usable predicate. What the recheck must not do
    is issue a statement that writes, and that is what this observes.
    """

    _READS = ("select", "pragma", "with", "explain")

    def __init__(self, conn: sqlite3.Connection, issued: list[str]) -> None:
        self._conn = conn
        self._issued = issued

    def _check(self, sql: str) -> None:
        self._issued.append(sql)
        head = sql.strip().split(None, 1)[0].lower() if sql.strip() else ""
        if head not in self._READS:
            raise AssertionError(f"integrity/recheck issued a non-read statement: {sql!r}")

    def execute(self, sql: str, params: tuple = ()):  # noqa: ANN201 -- sqlite3 cursor
        self._check(sql)
        return self._conn.execute(sql, params)

    def executemany(self, sql: str, params) -> None:  # noqa: ANN001, ANN201
        raise AssertionError(f"integrity/recheck issued a batch write: {sql!r}")

    def executescript(self, sql: str) -> None:
        raise AssertionError(f"integrity/recheck issued a script: {sql!r}")


class IntegrityRecheckPart:
    """Bound to a ``TestCase`` in ``tests/test_model_io``."""

    # --- fixtures -------------------------------------------------------------

    def _supervisor(self) -> Supervisor:
        """A supervisor carrying only the recheck cache; no lease, runtime dir, or database.

        Mirrors the ``__new__``-built gate fixture in ``tests/test_model_io`` and the gated-read
        fixture in ``tests/test_session_reads``: the seeded cache itself is proved separately
        against a really constructed supervisor.
        """

        supervisor = Supervisor.__new__(Supervisor)
        supervisor.log = _RecordingLog()
        supervisor._integrity_recheck_lock = threading.RLock()
        supervisor._integrity_recheck = Supervisor._unevaluated_integrity_recheck()
        return supervisor

    def _recheck(self, supervisor: Supervisor, scan, mode: str = "startup-safe") -> dict:
        """Route one recheck through the real control router with ``integrity_scan`` stubbed."""

        with mock.patch("kaizen_components.db.integrity_scan", scan):
            return supervisor._handle_control({"op": RECHECK_OP, "args": {"mode": mode}})

    # --- the mode is explicit -------------------------------------------------

    def test_an_unknown_mode_is_denied_and_the_scan_never_runs(self) -> None:
        """A typo must not fall through to whichever branch the handler happens to prefer."""

        supervisor = self._supervisor()
        scan = mock.Mock()
        for bad in ("startup_safe", "full", "", None, 5, True, ["startup-safe"]):
            with self.subTest(mode=bad):
                with mock.patch("kaizen_components.db.integrity_scan", scan):
                    reply = supervisor._handle_control({"op": RECHECK_OP, "args": {"mode": bad}})
                self.assertEqual(reply["status"], "DENIED", reply)
                self.assertEqual(reply["code"], "DENIED_INTEGRITY_MODE_UNKNOWN", reply)
                self.assertEqual(
                    reply["supported_modes"], list(integrity_report.SCAN_MODES), reply)
                self.assertIn("required_action", reply)
        scan.assert_not_called()

    def test_a_missing_mode_is_denied_rather_than_defaulted(self) -> None:
        """``integrity_scan`` defaults to ``operator-full``; the OP must never inherit that default."""

        supervisor = self._supervisor()
        scan = mock.Mock()
        with mock.patch("kaizen_components.db.integrity_scan", scan):
            reply = supervisor._handle_control({"op": RECHECK_OP, "args": {}})
        self.assertEqual(reply["code"], "DENIED_INTEGRITY_MODE_UNKNOWN", reply)
        scan.assert_not_called()

    def test_both_declared_modes_are_accepted_and_forwarded_verbatim(self) -> None:
        """The op does not translate the mode: what the caller named is what the scan is asked for."""

        for mode in integrity_report.SCAN_MODES:
            with self.subTest(mode=mode):
                supervisor = self._supervisor()
                scan = mock.Mock(return_value=_report(invariants=_CLEAN_INVARIANTS, mode=mode))
                reply = self._recheck(supervisor, scan, mode=mode)
                scan.assert_called_once_with(mode=mode)
                self.assertEqual(reply["status"], "OK", reply)
                self.assertEqual(reply["integrity"]["mode"], mode, reply)

    # --- the published summary ------------------------------------------------

    def test_a_clean_recheck_publishes_a_bounded_summary(self) -> None:
        """Names and counts reach the cache; scanner samples carrying row content do not."""

        supervisor = self._supervisor()
        scan = mock.Mock(return_value=_report(
            invariants=_VIOLATING_INVARIANTS, evaluated_at="2026-07-31T00:00:00+00:00"))
        reply = self._recheck(supervisor, scan)

        snapshot = reply["integrity"]
        self.assertIs(snapshot["evaluated"], True, snapshot)
        self.assertEqual(snapshot["mode"], "startup-safe", snapshot)
        self.assertEqual(snapshot["evaluated_at"], "2026-07-31T00:00:00+00:00", snapshot)
        self.assertIsNotNone(snapshot["checked_at"], snapshot)
        self.assertIs(snapshot["ok"], False, snapshot)
        self.assertIsNone(snapshot["code"], snapshot)
        self.assertEqual(sorted(snapshot["domains"]), sorted(integrity_report.DOMAINS), snapshot)

        block = snapshot["domains"]["model_provider_writes"]
        self.assertIs(block["ready"], False, block)
        self.assertEqual(
            [(item["invariant"], item["violations"]) for item in block["failures"]],
            [("provider_io_exact_append_only", 7), ("model_io_integrity", 3)],
            block,
        )
        self.assertIs(block["failures_truncated"], False, block)
        # The scanner's `sample` holds row content; the daemon-status surface must never carry it.
        self.assertNotIn("leaky-model-io-id", repr(snapshot), snapshot)
        self.assertNotIn("leaky-provider-io-id", repr(snapshot), snapshot)
        for name in ("sample", "invariants_checked", "orphaned_relationships"):
            self.assertNotIn(name, repr(snapshot), name)

    def test_every_snapshot_field_is_present_on_every_path(self) -> None:
        """A consumer never branches on absence, so the seed, the pass, and the fault agree in shape."""

        supervisor = self._supervisor()
        seed = dict(supervisor._integrity_recheck)
        passed = self._recheck(
            supervisor, mock.Mock(return_value=_report(invariants=_CLEAN_INVARIANTS)))["integrity"]
        faulted = self._recheck(
            supervisor, mock.Mock(side_effect=RuntimeError("scan unavailable")))["integrity"]
        self.assertEqual(sorted(seed), sorted(passed))
        self.assertEqual(sorted(seed), sorted(faulted))
        self.assertEqual(
            sorted(seed),
            ["checked_at", "code", "domains", "evaluated", "evaluated_at", "funnel_lifecycle",
             "mode", "ok"],
        )

    def test_the_response_carries_exactly_what_it_cached(self) -> None:
        """One truth: the reply and the cache are the same snapshot, so no consumer can disagree."""

        supervisor = self._supervisor()
        reply = self._recheck(
            supervisor, mock.Mock(return_value=_report(invariants=_CLEAN_INVARIANTS)))
        self.assertEqual(reply["integrity"], supervisor._integrity_recheck_snapshot())

    def test_the_recheck_reports_what_it_did_to_the_corpus_funnel(self) -> None:
        """3.3's funnel lifecycle rides the summary: a recheck that started nothing says so."""

        supervisor = self._supervisor()
        reply = self._recheck(
            supervisor, mock.Mock(return_value=_report(invariants=_CLEAN_INVARIANTS)))
        self.assertEqual(
            reply["integrity"]["funnel_lifecycle"],
            {"corpus_id": "code-vectors", "starts": [], "started": False, "shutdown": "none"},
        )

    # --- a failed recheck replaces stale readiness -----------------------------

    def test_a_violating_recheck_replaces_a_prior_green_cache(self) -> None:
        """The scan answered, and it answered badly: the green cache must not survive it."""

        supervisor = self._supervisor()
        self._recheck(supervisor, mock.Mock(return_value=_report(invariants=_CLEAN_INVARIANTS)))
        self.assertIs(supervisor._integrity_recheck_snapshot()["ok"], True)

        self._recheck(supervisor, mock.Mock(return_value=_report(invariants=_VIOLATING_INVARIANTS)))
        cached = supervisor._integrity_recheck_snapshot()
        self.assertIs(cached["ok"], False, cached)
        self.assertIs(cached["domains"]["model_provider_writes"]["ready"], False, cached)

    def test_a_raising_recheck_replaces_a_prior_green_cache(self) -> None:
        """CODEX I-05: a failed recheck replaces stale readiness; it never retains a prior green state."""

        supervisor = self._supervisor()
        self._recheck(supervisor, mock.Mock(return_value=_report(invariants=_CLEAN_INVARIANTS)))
        self.assertIs(supervisor._integrity_recheck_snapshot()["ok"], True)

        reply = self._recheck(supervisor, mock.Mock(side_effect=RuntimeError("scan unavailable")))
        cached = supervisor._integrity_recheck_snapshot()
        self.assertEqual(reply["integrity"], cached)
        self.assertIs(cached["evaluated"], False, cached)
        self.assertIsNone(cached["ok"], cached)
        self.assertEqual(cached["domains"], {}, cached)
        self.assertEqual(cached["code"], "DENIED_INTEGRITY_RECHECK_FAILED", cached)
        self.assertEqual(cached["mode"], "startup-safe", cached)
        self.assertIsNotNone(cached["checked_at"], cached)
        self.assertIsNone(cached["evaluated_at"], cached)
        self.assertEqual(len(supervisor.log.lines), 1, supervisor.log.lines)

    def test_a_denied_scan_carries_its_own_code_into_the_cache(self) -> None:
        """A ``KaizenDenied`` names why integrity could not be read; the cache keeps that name."""

        class _Denied(Exception):
            code = "DENIED_SCHEMA_DRIFT"

        supervisor = self._supervisor()
        self._recheck(supervisor, mock.Mock(side_effect=_Denied("drifted")))
        self.assertEqual(supervisor._integrity_recheck_snapshot()["code"], "DENIED_SCHEMA_DRIFT")

    def test_a_denied_mode_leaves_the_previous_recheck_intact(self) -> None:
        """An unknown mode is a rejected REQUEST, not a failed recheck: nothing was measured."""

        supervisor = self._supervisor()
        self._recheck(supervisor, mock.Mock(return_value=_report(invariants=_CLEAN_INVARIANTS)))
        before = supervisor._integrity_recheck_snapshot()
        supervisor._handle_control({"op": RECHECK_OP, "args": {"mode": "nope"}})
        self.assertEqual(supervisor._integrity_recheck_snapshot(), before)

    # --- atomic replacement ---------------------------------------------------

    def test_replacement_swaps_the_whole_cache_object(self) -> None:
        """The falsifiable half of atomicity: the cache is REPLACED, never edited field by field.

        Object identity is the assertion that a field-by-field writer fails, and it fails
        deterministically rather than depending on a thread interleaving.
        """

        supervisor = self._supervisor()
        seeded = supervisor._integrity_recheck
        self._recheck(supervisor, mock.Mock(return_value=_report(invariants=_CLEAN_INVARIANTS)))
        first = supervisor._integrity_recheck
        self.assertIsNot(first, seeded, "the seed object was edited instead of replaced")
        self.assertEqual(seeded, Supervisor._unevaluated_integrity_recheck())

        self._recheck(supervisor, mock.Mock(side_effect=RuntimeError("scan unavailable")))
        self.assertIsNot(supervisor._integrity_recheck, first, "the cache was edited in place")
        # The replaced object is still the snapshot it was: nothing edits a published one.
        self.assertIs(first["ok"], True, first)
        self.assertTrue(first["domains"], first)

    def test_a_published_snapshot_is_never_mutated_by_a_later_recheck(self) -> None:
        """What a caller was handed stays what it was, and editing it cannot reach the cache."""

        supervisor = self._supervisor()
        handed_out = self._recheck(
            supervisor, mock.Mock(return_value=_report(
                invariants=_CLEAN_INVARIANTS, evaluated_at="2026-07-31T00:00:01+00:00")))["integrity"]
        frozen = repr(handed_out)
        self._recheck(
            supervisor, mock.Mock(return_value=_report(
                invariants=_VIOLATING_INVARIANTS, mode="operator-full",
                evaluated_at="2026-07-31T00:00:02+00:00")), mode="operator-full")
        self.assertEqual(repr(handed_out), frozen)

        handed = supervisor._integrity_recheck_snapshot()
        handed["ok"] = "tampered"
        handed["domains"].clear()
        self.assertIs(supervisor._integrity_recheck_snapshot()["ok"], False)
        self.assertTrue(supervisor._integrity_recheck_snapshot()["domains"])

    def test_a_concurrent_reader_never_observes_a_half_written_cache(self) -> None:
        """Every observation is one WHOLE published snapshot; a hybrid of two would not be in the set.

        Membership, not a hand-picked invariant: any in-place edit of a published snapshot -- a
        header replaced before its domains, or a domain block swapped under a stale header -- yields
        a combination nothing ever published, whichever field the racing writer happened to touch.
        """

        supervisor = self._supervisor()
        reports = [
            _report(invariants=_CLEAN_INVARIANTS, evaluated_at=f"2026-07-31T00:00:{index:02d}+00:00")
            for index in range(2)
        ] + [
            _report(invariants=_VIOLATING_INVARIANTS,
                    evaluated_at=f"2026-07-31T00:01:{index:02d}+00:00")
            for index in range(2)
        ]
        # `checked_at` is a fresh stamp per call and is the one field that legitimately differs
        # between two publications of the same report; normalize it out of both sides.
        def stable(snapshot: dict) -> str:
            return repr({**snapshot, "checked_at": "-"})

        published = {
            stable(supervisor._integrity_recheck_summary("startup-safe", report, "-"))
            for report in reports
        }
        stop = threading.Event()
        torn: list[dict] = []
        observations = 0

        def read() -> None:
            nonlocal observations
            while not stop.is_set():
                snapshot = supervisor._integrity_recheck_snapshot()
                observations += 1
                if snapshot["evaluated"] and stable(snapshot) not in published:
                    torn.append(snapshot)

        reader = threading.Thread(target=read, name="recheck-reader")
        reader.start()
        try:
            for index in range(400):
                self._recheck(supervisor, mock.Mock(return_value=reports[index % len(reports)]))
        finally:
            stop.set()
            reader.join(timeout=10)
        self.assertFalse(reader.is_alive(), "reader thread did not settle")
        self.assertGreater(observations, 0, "the reader never ran")
        self.assertEqual(torn[:1], [], "a reader observed a snapshot nothing ever published")

    # --- read-only, and no implicit funnel ------------------------------------

    def test_a_startup_safe_recheck_starts_no_funnel(self) -> None:
        """The whole point of the explicit mode: ``startup-safe`` may not reach the corpus shard."""

        supervisor = self._supervisor()
        spawn = mock.Mock(side_effect=AssertionError("the recheck spawned a corpus funnel"))
        shard_scan = mock.Mock(side_effect=AssertionError("the recheck opened the corpus shard"))
        with mock.patch.object(db, "REFERENCES", []), \
                mock.patch.object(db, "ensure_schema"), \
                mock.patch.object(db, "read_retry", side_effect=lambda operation: operation(None)), \
                mock.patch.object(agent_runs, "find_child_leaks",
                                  return_value=_clean("parent_completed_with_live_children")), \
                mock.patch("kaizen_components.orchestration.model_io_protocol.scan_model_io_invariants",
                           return_value=_clean("model_io_integrity")), \
                mock.patch("kaizen_components.orchestration.provider_io_store.scan_provider_io_invariants",
                           return_value=_clean("provider_io_exact_append_only")), \
                mock.patch("kaizen_components.code_vectors.integrity.scan_code_line_audit_invariants",
                           return_value=[_clean("verification_code_singletons")]), \
                mock.patch("kaizen_components.code_vectors.integrity.scan_code_vector_shard_invariants",
                           shard_scan), \
                mock.patch("kaizen_components.vector_registry.corpus_row",
                           return_value={"corpus_id": "code-vectors"}), \
                mock.patch("kaizen_components.vector_registry.shard_file",
                           return_value=_ShardPath(True)), \
                mock.patch.object(vector_store, "funnel_is_live",
                                  side_effect=AssertionError("startup-safe pings no funnel")), \
                mock.patch.object(vector_store, "_spawn_funnel", spawn):
            reply = supervisor._handle_control({"op": RECHECK_OP, "args": {"mode": "startup-safe"}})

        self.assertEqual(reply["status"], "OK", reply)
        derived = reply["integrity"]["domains"]["derived_vectors"]
        self.assertIs(derived["evaluated"], False, derived)
        self.assertIsNone(derived["ready"], derived)
        self.assertIs(derived["retryable"], True, derived)
        spawn.assert_not_called()
        shard_scan.assert_not_called()

    def test_the_recheck_issues_no_write_to_the_control_database(self) -> None:
        """Read-only is observed statement by statement against a real schema, not asserted."""

        with temp_test_root(prefix="kaizen-recheck-") as root:
            path = control_db_fixture(root)
            conn = sqlite3.connect(str(path), timeout=5.0, isolation_level=None)
            try:
                before = hashlib.sha256("\n".join(conn.iterdump()).encode("utf-8")).hexdigest()
                issued: list[str] = []
                proxy = _ReadOnlyConn(conn, issued)
                supervisor = self._supervisor()
                with mock.patch.object(db, "ensure_schema"), \
                        mock.patch.object(db, "read_retry",
                                          side_effect=lambda operation: operation(proxy)), \
                        mock.patch.object(agent_runs, "find_child_leaks",
                                          return_value=_clean("parent_completed_with_live_children")), \
                        mock.patch(
                            "kaizen_components.orchestration.model_io_protocol.scan_model_io_invariants",
                            return_value=_clean("model_io_integrity")), \
                        mock.patch(
                            "kaizen_components.orchestration.provider_io_store.scan_provider_io_invariants",
                            return_value=_clean("provider_io_exact_append_only")), \
                        mock.patch(
                            "kaizen_components.code_vectors.integrity.scan_code_line_audit_invariants",
                            return_value=[_clean("verification_code_singletons")]), \
                        mock.patch("kaizen_components.vector_registry.corpus_row",
                                   return_value={"corpus_id": "code-vectors"}), \
                        mock.patch("kaizen_components.vector_registry.shard_file",
                                   side_effect=OSError("no shard on a fresh fixture")), \
                        mock.patch.object(vector_store, "_spawn_funnel",
                                          side_effect=AssertionError("the recheck spawned a funnel")):
                    reply = supervisor._handle_control(
                        {"op": RECHECK_OP, "args": {"mode": "startup-safe"}})
                after = hashlib.sha256("\n".join(conn.iterdump()).encode("utf-8")).hexdigest()
            finally:
                conn.close()

        self.assertEqual(reply["status"], "OK", reply)
        # The reference sweep really ran: every declared pair issued its own count and sample read.
        self.assertGreaterEqual(len(issued), 2 * len(db.REFERENCES), len(issued))
        self.assertEqual(before, after, "the recheck changed the control database")

    # --- projection and routing ----------------------------------------------

    def test_the_cached_summary_reaches_the_status_payload(self) -> None:
        """CODEX I-05: the mode and the timestamps agree between the op and the status surface.

        Run against a really constructed supervisor rather than the ``__new__`` fixture, because the
        claim under test is that the projection reaches the payload a live daemon serves. Only the
        status op's own control-database leg is stubbed; it already fails closed to -1 sentinels.
        """

        with temp_test_root(prefix="kaizen-recheck-status-") as root:
            supervisor = Supervisor(root)
            try:
                before = self._status(supervisor)["integrity"]
                self.assertIs(before["evaluated"], False, before)
                self.assertIsNone(before["mode"], before)
                self.assertEqual(before["code"], "DENIED_INTEGRITY_NOT_RECHECKED", before)

                reply = self._recheck(
                    supervisor,
                    mock.Mock(return_value=_report(
                        invariants=_VIOLATING_INVARIANTS, mode="operator-full",
                        evaluated_at="2026-07-31T00:00:03+00:00")),
                    mode="operator-full",
                )
                projected = self._status(supervisor)["integrity"]
            finally:
                supervisor._booted = False
                supervisor.shutdown()

        self.assertEqual(projected, reply["integrity"])
        self.assertEqual(projected["mode"], "operator-full", projected)
        self.assertEqual(projected["evaluated_at"], "2026-07-31T00:00:03+00:00", projected)
        self.assertIs(projected["domains"]["model_provider_writes"]["ready"], False, projected)

    def _status(self, supervisor: Supervisor) -> dict:
        """``status_payload`` with only its database leg stubbed; everything else is the real path."""

        with mock.patch("kaizen_components.db.connect", side_effect=OSError("no control db here")):
            return supervisor.status_payload()

    def test_the_router_dispatches_the_recheck_op(self) -> None:
        """The op is routed, and it is routed INSIDE the in-flight guard that defers teardown."""

        supervisor = self._supervisor()
        observed: list[int] = []

        def scan(*, mode: str) -> dict:
            observed.append(supervisor._control_in_flight)
            return _report(invariants=_CLEAN_INVARIANTS, mode=mode)

        reply = self._recheck(supervisor, scan)
        self.assertEqual(reply["status"], "OK", reply)
        self.assertEqual(observed, [1], "the recheck must run inside the in-flight counter")
        self.assertEqual(supervisor._control_in_flight, 0)

    def test_the_unknown_op_denial_names_the_recheck_family(self) -> None:
        """The fallthrough's required_action is the only op index a loopback caller ever sees."""

        supervisor = self._supervisor()
        reply = supervisor._handle_control({"op": "integrity/nope", "args": {}})
        self.assertEqual(reply["code"], "DENIED_UNKNOWN_OP", reply)
        self.assertIn(RECHECK_OP, reply["required_action"], reply)

    def test_a_constructed_supervisor_seeds_an_unevaluated_cache(self) -> None:
        """The seed is real ``__init__`` state, not something only a fixture ever sets."""

        with temp_test_root(prefix="kaizen-recheck-seed-") as root:
            supervisor = Supervisor(root)
            try:
                self.assertEqual(
                    supervisor._integrity_recheck, Supervisor._unevaluated_integrity_recheck())
                self.assertIsNotNone(supervisor._integrity_recheck_lock)
            finally:
                supervisor._booted = False
                supervisor.shutdown()


if __name__ == "__main__":
    unittest.main()
