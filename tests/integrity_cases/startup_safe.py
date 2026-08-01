"""The startup-safe scan mode: boot leaves the vector plane alone entirely (ARC-063, D-05).

``DEFAULT_IDLE_SECONDS`` self-stops an idle corpus funnel, so "no funnel is answering" is the STEADY
state by the time anything reads status. A boot scan that opens the shard therefore starts a daemon
on every restart, and a report that calls the unread shard ``degraded`` holds the notification badge
permanently lit over a claim it never verified.

ARC-063 bars automatic startup from starting a stopped funnel AND from prolonging a running one, so
"scan it when one happens to be live" is not available either: every served vector op resets the
funnel's idle clock (``vector_funnel.py:143``, ``:150``). Startup-safe therefore issues no vector op
at all and reports ``not_evaluated`` with a null ``evaluated_at`` and no readiness claim.
"""

from __future__ import annotations

from unittest import mock

from kaizen_components import agent_runs, db, vector_store
from kaizen_components.database_lifecycle import queries_and_integrity


def _clean(name: str) -> dict[str, object]:
    return {"invariant": name, "violations": 0, "sample": []}


class _ShardPath:
    """Stands in for the resolved shard path. No file is created: importing ``kaizen_components``
    redirects the process temp roots into the live plane (``paths.ensure_runtime_dirs``), so a real
    temporary file here would be a live-plane write."""

    def __init__(self, exists: bool) -> None:
        self._exists = exists

    def exists(self) -> bool:
        return self._exists


class StartupSafeScanPart:
    """Bound to a ``TestCase`` in ``tests/test_schema``."""

    def _scan(self, *, mode: str, shard_exists: bool, funnel_live: bool,
              shard_results: list | None = None) -> tuple[dict, mock.Mock, mock.Mock, mock.Mock]:
        """Run the real ``integrity_scan`` with every control leg stubbed and the vector plane observed."""

        shard_scan = mock.Mock(return_value=list(
            shard_results if shard_results is not None else [_clean("code_vector_blank_absence")]
        ))
        spawn = mock.Mock(side_effect=AssertionError("boot spawned a corpus funnel"))
        is_live = mock.Mock(return_value=funnel_live)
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
                           return_value=_ShardPath(shard_exists)), \
                mock.patch.object(vector_store, "funnel_is_live", is_live), \
                mock.patch.object(vector_store, "_spawn_funnel", spawn):
            report = queries_and_integrity.integrity_scan(mode=mode)
        return report, shard_scan, spawn, is_live

    def test_startup_safe_leaves_a_stopped_funnel_stopped_and_reports_not_evaluated(self) -> None:
        """Shard on disk, nothing answering: the plane is unread, not broken, and nothing is started."""

        report, shard_scan, spawn, _ = self._scan(
            mode="startup-safe", shard_exists=True, funnel_live=False)
        self.assertEqual(report["scan_mode"], "startup-safe")
        derived = report["domains"]["derived_vectors"]
        self.assertEqual(derived["state"], "not_evaluated", derived)
        self.assertIs(derived["evaluated"], False, derived)
        self.assertIsNone(derived["evaluated_at"], derived)
        # ARC-063: no inferred clean state about data it did not read. Not ``True``, not ``False``.
        self.assertIsNone(derived["ready"], derived)
        self.assertIs(derived["retryable"], True, derived)
        shard_scan.assert_not_called()
        spawn.assert_not_called()

    def test_startup_safe_reports_absent_when_no_shard_was_ever_built(self) -> None:
        """A fresh workspace has nothing to evaluate; ``absent`` is the honest word, not ``degraded``."""

        report, shard_scan, spawn, _ = self._scan(
            mode="startup-safe", shard_exists=False, funnel_live=False)
        derived = report["domains"]["derived_vectors"]
        self.assertEqual(derived["state"], "absent", derived)
        # A registry read and a stat are a verdict, and neither is a funnel op.
        self.assertIs(derived["evaluated"], True, derived)
        self.assertIs(derived["ready"], True, derived)
        self.assertIs(derived["retryable"], False, derived)
        shard_scan.assert_not_called()
        spawn.assert_not_called()

    def test_startup_safe_does_not_prolong_a_funnel_that_is_already_live(self) -> None:
        """ARC-063 bars prolonging as well as starting: every served op resets the funnel idle clock."""

        report, shard_scan, spawn, is_live = self._scan(
            mode="startup-safe", shard_exists=True, funnel_live=True)
        derived = report["domains"]["derived_vectors"]
        self.assertEqual(derived["state"], "not_evaluated", derived)
        self.assertIsNone(derived["evaluated_at"], derived)
        shard_scan.assert_not_called()
        spawn.assert_not_called()
        # Not even a ping: a liveness answer would change nothing this mode is allowed to report.
        is_live.assert_not_called()

    def test_startup_safe_still_evaluates_every_control_plane_domain(self) -> None:
        """Boot's own dependency must be measured, not skipped: only the derived plane is deferred."""

        report, _, _, _ = self._scan(mode="startup-safe", shard_exists=True, funnel_live=False)
        for domain in ("record_reads", "model_provider_writes", "q11_inventory"):
            block = report["domains"][domain]
            self.assertIs(block["evaluated"], True, domain)
            self.assertIs(block["ready"], True, domain)
            self.assertIs(block["retryable"], False, domain)
        self.assertGreaterEqual(report["domains"]["model_provider_writes"]["checks"], 1, report)

    def test_a_scanned_shard_that_violates_is_degraded(self) -> None:
        """``degraded`` survives in the enum for exactly the case it is true of."""

        report, _, _, _ = self._scan(
            mode="operator-full", shard_exists=True, funnel_live=True,
            shard_results=[{"invariant": "code_vector_blank_absence", "violations": 2, "sample": []}],
        )
        derived = report["domains"]["derived_vectors"]
        self.assertEqual(derived["state"], "degraded", derived)
        self.assertIs(derived["ready"], False, derived)
        self.assertEqual(
            [failure["id"] for failure in derived["failures"]], ["vec.code_vector_blank_absence"], derived,
        )
        self.assertIs(derived["failures"][0]["retryable"], False, derived)

    def test_operator_full_scans_the_plane_without_consulting_the_liveness_probe(self) -> None:
        """The operator's sweep is allowed to start a funnel; only boot is not."""

        report, shard_scan, _, is_live = self._scan(
            mode="operator-full", shard_exists=False, funnel_live=False)
        self.assertEqual(report["scan_mode"], "operator-full")
        shard_scan.assert_called_once_with()
        is_live.assert_not_called()

    def test_an_unknown_scan_mode_is_refused(self) -> None:
        """Modes are a closed set; a typo must not silently select the funnel-touching branch."""

        with self.assertRaises(ValueError):
            queries_and_integrity.integrity_scan(mode="startup_safe")
