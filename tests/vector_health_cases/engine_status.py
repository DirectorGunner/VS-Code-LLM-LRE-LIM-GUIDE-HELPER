"""Vector health on the daemon status surface, fed from the partitioned report and nothing else.

Three properties are load-bearing and each is proved separately.

**The status surface carries the derived-vector plane at all.** Before this task the daemon's status
payload carried an integrity block whose ``domains`` map was empty until an operator explicitly ran
``integrity/recheck`` -- so the Fleet tree and the Bell had no vector-plane fact to render in the
steady state. Boot already runs one ``integrity_scan(mode="startup-safe")`` for the model-I/O gate and
threw every other domain away; that same report is now published as the cached evaluation.

**One source.** The block is the partitioned report's own ``derived_vectors`` block, projected by the
same ``_integrity_recheck_summary`` an operator recheck uses. There is no second scan, no second cache,
and no read of ``code_vectors.status`` or ``vector_store`` from the status path.

**No funnel is started or prolonged (ARC-063).** ``code_vectors/status.py`` opens the shard through
``vector_store.request``, which SPAWNS a funnel when none answers, and every served op resets the
funnel's idle clock. A status read that reached either would violate ARC-063 on every poll tick, so the
funnel seams are armed to raise in the tests that produce a payload.
"""

from __future__ import annotations

from unittest import mock

from kaizen_components import vector_store
from kaizen_components.database_lifecycle import integrity_report
from kaizen_components.orchestration.supervision import boot_control
from kaizen_components.orchestration.supervisor import Supervisor
from tests._fixture_isolation import temp_test_root

_CONTROL_INVARIANTS = (
    {"invariant": "parent_completed_with_live_children", "violations": 0, "sample": []},
    {"invariant": "model_io_integrity", "violations": 0, "sample": []},
    {"invariant": "provider_io_exact_append_only", "violations": 0, "sample": []},
    {"invariant": "verification_code_singletons", "violations": 0, "sample": []},
)


def _report(
    *,
    invariants: tuple[dict[str, object], ...] = _CONTROL_INVARIANTS,
    relationships: tuple[dict[str, object], ...] = (),
    mode: str = "startup-safe",
    derived: dict[str, object] | None = None,
    evaluated_at: str | None = None,
) -> dict[str, object]:
    """One scan result assembled through the REAL partition, never a hand-written domain block.

    A hand-written block keeps passing after the partition it stands in for has drifted away from it,
    which is the failure mode this whole task exists to avoid on the surfaces downstream.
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
    }
    report.update(integrity_report.partition(
        relationships=list(relationships), invariants=list(invariants), mode=mode,
        derived=derived, evaluated_at=evaluated_at,
    ))
    return report


def _unread_shard_report() -> dict[str, object]:
    """A shard file that exists and was deliberately not opened: ``not_evaluated`` (D-05)."""

    return _report(derived=integrity_report.derived_vector_plane(None, present=True))


def _absent_shard_report() -> dict[str, object]:
    """No shard at all. The registry and the filesystem answered, so this IS a verdict."""

    return _report(derived=integrity_report.derived_vector_plane(None, present=False))


def _degraded_shard_report() -> dict[str, object]:
    """A shard that WAS scanned and DID violate -- the only state that may reach the Bell."""

    violated = ({"invariant": "code_vector_native_shape", "violations": 3, "sample": ["leaky-row-id"]},)
    invariants = _CONTROL_INVARIANTS + violated
    return _report(
        invariants=invariants, mode="operator-full",
        derived=integrity_report.derived_vector_plane(
            list(violated), present=True, evaluated_at="2026-07-31T00:00:07+00:00"),
        evaluated_at="2026-07-31T00:00:07+00:00",
    )


class EngineVectorHealthPart:
    """Cases mounted on ``tests/test_model_io.py``; see this module's docstring for the properties."""

    # --- helpers ----------------------------------------------------------

    def _boot_gate(self, supervisor: Supervisor, report: object, *, error: Exception | None = None):
        """Run the real ``_initialize_model_io`` with only the control plane stubbed.

        Every vector seam is armed to raise: ``startup-safe`` must reach none of them, so an
        implementation that consulted the funnel to fill the block fails here rather than silently
        prolonging a funnel on every daemon start.
        """

        scan = mock.Mock(side_effect=error) if error is not None else mock.Mock(return_value=report)
        with mock.patch("kaizen_components.db.ensure_schema"), \
                mock.patch("kaizen_components.db.integrity_scan", scan), \
                mock.patch("kaizen_components.db.fetch_all", return_value=[]), \
                mock.patch.object(boot_control, "recover_stranded_model_io", return_value=[]), \
                mock.patch.object(vector_store, "_spawn_funnel",
                                  side_effect=AssertionError("boot spawned a vector funnel")), \
                mock.patch.object(vector_store, "request",
                                  side_effect=AssertionError("boot issued a funnel request")):
            supervisor._initialize_model_io()
        return scan

    def _status(self, supervisor: Supervisor) -> dict:
        """``status_payload`` with only its own control-database leg stubbed.

        That leg already fails closed to -1 sentinels, so stubbing it changes nothing this task
        asserts; every other path in the payload is the real one a live daemon serves.
        """

        with mock.patch("kaizen_components.db.connect", side_effect=OSError("no control db here")), \
                mock.patch.object(vector_store, "_spawn_funnel",
                                  side_effect=AssertionError("a status read spawned a vector funnel")), \
                mock.patch.object(vector_store, "request",
                                  side_effect=AssertionError("a status read issued a funnel request")):
            return supervisor.status_payload()

    def _derived(self, supervisor: Supervisor) -> dict:
        """The derived-vector domain block as a status consumer receives it."""

        return self._status(supervisor)["integrity"]["domains"]["derived_vectors"]

    def _supervisor(self, prefix: str):
        """An isolated root a really-constructed Supervisor can own; its cache and lock are real."""

        return temp_test_root(prefix=prefix)

    # --- the block reaches the status surface at all ----------------------

    def test_boot_publishes_the_derived_vector_plane_into_the_status_payload(self) -> None:
        """The surface Fleet and the Bell read exists from boot, not only after an operator recheck."""

        with self._supervisor("kaizen-38-publish-") as root:
            supervisor = Supervisor(root)
            try:
                seed = self._status(supervisor)["integrity"]
                self.assertEqual(seed["domains"], {}, "fixture precondition: nothing evaluated yet")

                self._boot_gate(supervisor, _unread_shard_report())
                integrity = self._status(supervisor)["integrity"]
            finally:
                supervisor._booted = False
                supervisor.shutdown()

        self.assertIs(integrity["evaluated"], True, integrity)
        self.assertEqual(
            sorted(integrity["domains"]), sorted(integrity_report.DOMAINS),
            "every domain the partition carries reaches the status surface",
        )
        self.assertIn("state", integrity["domains"]["derived_vectors"], integrity["domains"])

    def test_the_published_boot_evaluation_names_the_startup_safe_mode(self) -> None:
        """A consumer must be able to tell a plane nobody read from a plane that was read and is clean."""

        with self._supervisor("kaizen-38-mode-") as root:
            supervisor = Supervisor(root)
            try:
                scan = self._boot_gate(supervisor, _unread_shard_report())
                integrity = self._status(supervisor)["integrity"]
            finally:
                supervisor._booted = False
                supervisor.shutdown()

        scan.assert_called_once_with(mode="startup-safe")
        self.assertEqual(integrity["mode"], "startup-safe", integrity)
        self.assertIsNotNone(integrity["checked_at"], integrity)

    # --- D-05 / ARC-063: what an unread plane is allowed to claim ----------

    def test_an_unread_shard_reaches_status_as_not_evaluated_with_no_readiness_claim(self) -> None:
        """ARC-063: no inferred clean OR degraded state about data that was not read."""

        with self._supervisor("kaizen-38-unread-") as root:
            supervisor = Supervisor(root)
            try:
                self._boot_gate(supervisor, _unread_shard_report())
                derived = self._derived(supervisor)
            finally:
                supervisor._booted = False
                supervisor.shutdown()

        self.assertEqual(derived["state"], "not_evaluated", derived)
        self.assertIs(derived["evaluated"], False, derived)
        self.assertIsNone(derived["ready"], "a null verdict, never an inferred True or False")
        self.assertIsNone(derived["evaluated_at"], derived)
        self.assertIs(derived["retryable"], True, "unread is exactly the retryable case")
        self.assertEqual(derived["failures"], [], derived)

    def test_an_absent_shard_reaches_status_as_absent_rather_than_not_evaluated(self) -> None:
        """The registry and the filesystem answered without a funnel, so absence IS a verdict."""

        with self._supervisor("kaizen-38-absent-") as root:
            supervisor = Supervisor(root)
            try:
                self._boot_gate(supervisor, _absent_shard_report())
                derived = self._derived(supervisor)
            finally:
                supervisor._booted = False
                supervisor.shutdown()

        self.assertEqual(derived["state"], "absent", derived)
        self.assertIs(derived["evaluated"], True, derived)
        self.assertIs(derived["ready"], True, derived)
        self.assertIs(derived["retryable"], False, derived)

    def test_a_scanned_and_violating_shard_reaches_status_as_degraded_and_names_its_invariants(self) -> None:
        """``degraded`` is a claim about the DATA and survives to the surface with its failing checks."""

        with self._supervisor("kaizen-38-degraded-") as root:
            supervisor = Supervisor(root)
            try:
                self._boot_gate(supervisor, _degraded_shard_report())
                derived = self._derived(supervisor)
            finally:
                supervisor._booted = False
                supervisor.shutdown()

        self.assertEqual(derived["state"], "degraded", derived)
        self.assertIs(derived["evaluated"], True, derived)
        self.assertIs(derived["ready"], False, derived)
        self.assertEqual(derived["violations"], 3, derived)
        self.assertEqual(
            derived["failures"], [{"invariant": "code_vector_native_shape", "violations": 3}],
            "names and counts only -- the scanner sample carries row content",
        )

    def test_no_scanner_sample_row_content_reaches_the_status_surface(self) -> None:
        """The status payload crosses a process boundary; a sampled row id must not travel on it."""

        import json

        with self._supervisor("kaizen-38-sample-") as root:
            supervisor = Supervisor(root)
            try:
                self._boot_gate(supervisor, _degraded_shard_report())
                integrity = self._status(supervisor)["integrity"]
            finally:
                supervisor._booted = False
                supervisor.shutdown()

        serialized = json.dumps(integrity)
        self.assertNotIn("leaky-row-id", serialized)
        self.assertNotIn("sample", serialized)

    # --- one source, no funnel -------------------------------------------

    def test_producing_the_status_payload_starts_no_funnel_and_reads_no_second_source(self) -> None:
        """ARC-063 on the poll path: the payload is built from the cached report and nothing else."""

        from kaizen_components.code_vectors import status as vector_status

        with self._supervisor("kaizen-38-nostart-") as root:
            supervisor = Supervisor(root)
            try:
                self._boot_gate(supervisor, _unread_shard_report())
                with mock.patch.object(vector_status, "status_read",
                                       side_effect=AssertionError("status read the Q12 surface")), \
                        mock.patch.object(vector_store, "request",
                                          side_effect=AssertionError("status opened the shard")), \
                        mock.patch.object(vector_store, "funnel_is_live",
                                          side_effect=AssertionError("status probed the funnel")), \
                        mock.patch("kaizen_components.db.integrity_scan",
                                   side_effect=AssertionError("status rescanned instead of projecting")):
                    derived = self._derived(supervisor)
            finally:
                supervisor._booted = False
                supervisor.shutdown()

        self.assertEqual(derived["state"], "not_evaluated", derived)

    def test_a_derived_vector_fault_does_not_darken_the_provider_plane_on_the_status_surface(self) -> None:
        """ARC-066: an operation consults only the domains it depends on, and the surface shows both."""

        with self._supervisor("kaizen-38-partition-") as root:
            supervisor = Supervisor(root)
            try:
                self._boot_gate(supervisor, _degraded_shard_report())
                payload = self._status(supervisor)
            finally:
                supervisor._booted = False
                supervisor.shutdown()

        self.assertIs(payload["model_io"]["ready"], True, payload["model_io"])
        self.assertIs(payload["integrity"]["domains"]["model_provider_writes"]["ready"], True)
        self.assertIs(payload["integrity"]["domains"]["derived_vectors"]["ready"], False)
        self.assertIs(payload["integrity"]["ok"], False, "the operator aggregate still reports the fault")

    # --- failure and replacement -----------------------------------------

    def test_a_failed_boot_scan_publishes_an_unevaluated_evaluation_rather_than_nothing(self) -> None:
        """A daemon that could not evaluate says so on its status surface; it never stays silent."""

        with self._supervisor("kaizen-38-failed-") as root:
            supervisor = Supervisor(root)
            try:
                self._boot_gate(supervisor, None, error=RuntimeError("control database unreadable"))
                integrity = self._status(supervisor)["integrity"]
            finally:
                supervisor._booted = False
                supervisor.shutdown()

        self.assertIs(integrity["evaluated"], False, integrity)
        self.assertEqual(integrity["mode"], "startup-safe", integrity)
        self.assertEqual(integrity["code"], "DENIED_INTEGRITY_RECHECK_FAILED", integrity)
        self.assertEqual(integrity["domains"], {}, "no domain verdict survives a scan that never ran")

    def test_an_operator_recheck_replaces_the_boot_evaluation(self) -> None:
        """One cache, one source: the later evaluation wins outright rather than merging into the boot one."""

        with self._supervisor("kaizen-38-replace-") as root:
            supervisor = Supervisor(root)
            try:
                self._boot_gate(supervisor, _unread_shard_report())
                self.assertEqual(self._derived(supervisor)["state"], "not_evaluated")

                with mock.patch("kaizen_components.db.integrity_scan",
                                return_value=_degraded_shard_report()):
                    reply = supervisor._handle_integrity_recheck({"mode": "operator-full"})
                derived = self._derived(supervisor)
            finally:
                supervisor._booted = False
                supervisor.shutdown()

        self.assertEqual(reply["status"], "OK", reply)
        self.assertEqual(reply["integrity"]["mode"], "operator-full", reply["integrity"])
        self.assertEqual(derived["state"], "degraded", derived)

    def test_the_boot_evaluation_survives_a_partially_constructed_supervisor(self) -> None:
        """``__new__``-built fixtures seed no cache lock; publishing must degrade, never raise into boot.

        The published snapshot is asserted on the attribute rather than through
        ``_integrity_recheck_snapshot``, because that reader deliberately answers the unevaluated seed
        when no lock exists (3.5 D-8) -- a fixture-only path, and one this task does not widen.
        """

        supervisor = Supervisor.__new__(Supervisor)
        lines: list[str] = []
        supervisor.log = lines.append
        supervisor.nonce = "vector-health-fixture"
        supervisor._model_io_store = object()
        supervisor._gate_domains = None
        supervisor._model_io_status = None

        self._boot_gate(supervisor, _unread_shard_report())

        self.assertIs(supervisor._model_io_status["ready"], True, supervisor._model_io_status)
        published = supervisor._integrity_recheck
        self.assertEqual(published["domains"]["derived_vectors"]["state"], "not_evaluated", published)
