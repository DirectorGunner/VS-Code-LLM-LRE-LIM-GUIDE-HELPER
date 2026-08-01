"""Plan task 7.2 — the routine Q12 status read answers from the control projection, never a funnel.

ARC-063 has two halves and this task turns on the second one: automatic startup, status reads, and
interface polling "MUST NOT start a stopped vector funnel **or prolong a running one**". Starting was
already visible — ``vector_store.request`` spawns a daemon when none answers (``vector_store.py:119``).
Prolonging was not: ``FunnelService.handle`` returns the ping payload at ``vector_funnel.py:478-479``
BEFORE the handler block, and stamps ``self.last_op`` at ``:520`` and ``:530`` for every other op, and
the idle sweep at ``:1314`` compares that stamp. So a bare ``ping`` costs a funnel nothing, while the
typed ``vector/status-projection`` read the status action used to issue reset the idle clock on every
tick — and the extension polls that action on a 60-second fallback timer
(``extension/src/healthProjection.ts:24``, ``:278-288``). A funnel with a 300-second idle timeout could
therefore never exit while one chat panel was open.

The repair routes the routine read onto task 7.1's ``code_vector_status_projection`` table, which the
Q12 lanes write **after** their shard transaction returns. ``status._shard_status_rows`` is deliberately
left alone: it is the LIVE read, and ``status_projection.project`` is its one remaining caller — a lane
that is already holding the funnel it is about to describe.

Six environment states are named in the plan's proof set and each is a separate case here, because the
whole claim is that the read behaves identically in all of them: **absent**, **stopped**, **idle**,
**stale**, **starting**, **live**. Two proof mechanisms are used, and they answer different questions:

- *Armed seams.* Every ``vector_store`` entry point that could reach a funnel is replaced with one that
  raises ``AssertionError`` — which ``status.py``'s ``except KaizenDenied`` cannot absorb, so a read
  that touches any of them fails the test instead of degrading quietly. This answers "does it start
  one".
- *A real service.* ``InProcessFunnel`` is an actual ``FunnelService``; its ``last_op`` is sampled
  before and after the read. This answers "does it prolong one", which no mock can.
"""

from __future__ import annotations

import sqlite3
import unittest
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Iterator
from unittest import mock

from kaizen_components import vector_store
from kaizen_components.vector_funnel import FUNNEL_PROTOCOL
from kaizen_components.code_vectors import status as status_module
from kaizen_components.code_vectors import status_projection
from tests._fixture_isolation import (
    assert_no_violations,
    clear_violations,
    control_db_fixture,
    temp_test_root,
)
from tests.vector_atomicity_cases.support import CORPUS_ID, InProcessFunnel

EPOCH = "2026-07-30T00:00:00+00:00"
LATER = "2026-07-31T00:00:00+00:00"
CONTROL_STAMP = "2026-07-31T00:00:00+00:00"

#: The ten build-view columns ``_shard_status_rows`` returns, in its order.
BUILD_ROW = ("ready", 0, "file-1", "line-1", 4, 12, 12, None, None, EPOCH)


@contextmanager
def corpus_registry(*, present: bool = True, shard: Path | None = None) -> Iterator[None]:
    """Bind the corpus registry so the shard-file probe answers without touching the live plane."""

    absent_or_present = SimpleNamespace(exists=lambda: present)
    with mock.patch("kaizen_components.vector_registry.corpus_row",
                    return_value={"corpus_id": CORPUS_ID, "corpus_type": "code",
                                  "shard_filename": "code-vectors.db"}), \
            mock.patch("kaizen_components.vector_registry.shard_file",
                       return_value=shard if shard is not None else absent_or_present):
        yield


@contextmanager
def armed_funnel_seams() -> Iterator[None]:
    """Every ``vector_store`` seam that could reach a funnel, armed to fail the test if touched.

    ``AssertionError`` on purpose: ``status.py`` catches ``KaizenDenied`` and degrades, so a denial
    would be absorbed and prove nothing. ``funnel_is_live`` is armed with the rest even though a bare
    ``ping`` does not reset the idle clock — a routine read has no reason to open the socket at all,
    and leaving it unarmed would let a later edit reintroduce a per-poll round trip unnoticed.

    The ``shard_conn`` seam is no longer listed because plan task 6.3 deleted it; every surviving
    route to the shard passes through ``request`` or ``_send``, which are both armed here.
    """

    seams = {
        "_spawn_funnel": "a routine status read spawned a vector funnel",
        "_send": "a routine status read opened the funnel socket",
        "request": "a routine status read issued a funnel request",
        "funnel_is_live": "a routine status read probed the funnel",
    }
    with mock.patch.multiple(
        vector_store,
        **{name: mock.DEFAULT for name in seams},
    ) as patched:
        for name, message in seams.items():
            patched[name].side_effect = AssertionError(message)
        yield


class ControlPlane:
    """A throwaway control database standing in for ``db.read_retry`` / ``db.write_tx``.

    Built by ``control_db_fixture`` from the engine's own DDL, so the projection statements and the
    status action's own control legs run against the real declared tables (7.1's fixture, reused
    rather than re-invented).
    """

    def __init__(self, root: Path, revision: int = 0) -> None:
        self.path = control_db_fixture(root, "no-start-control.db")
        self.conn = sqlite3.connect(str(self.path), isolation_level=None)
        self.conn.execute(
            "INSERT OR REPLACE INTO verification_code_inventory_state"
            " (state_id, inventory_revision, updated_at) VALUES (1,?,?)",
            (revision, CONTROL_STAMP),
        )

    def write_tx(self, operation: Any) -> Any:
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            result = operation(self.conn, 1)
        except BaseException:
            self.conn.execute("ROLLBACK")
            raise
        self.conn.execute("COMMIT")
        return result

    def read_retry(self, operation: Any) -> Any:
        return operation(self.conn)

    def set_revision(self, revision: int) -> None:
        self.conn.execute(
            "UPDATE verification_code_inventory_state SET inventory_revision=? WHERE state_id=1",
            (revision,),
        )

    def close(self) -> None:
        self.conn.close()


class _RoutingCase(unittest.TestCase):
    """A guarded temp root, one real control database, and both control seams bound to it."""

    revision = 4

    def setUp(self) -> None:
        clear_violations()
        self.addCleanup(assert_no_violations)
        root = temp_test_root("kaizen-no-start-status-")
        self.root = root.__enter__()
        self.addCleanup(root.__exit__, None, None, None)
        self.control = ControlPlane(self.root, revision=self.revision)
        self.addCleanup(self.control.close)
        for module, name, target in (
            (status_module, "read_retry", self.control.read_retry),
            (status_projection, "read_retry", self.control.read_retry),
            (status_projection, "write_tx", self.control.write_tx),
        ):
            patcher = mock.patch.object(module, name, target)
            patcher.start()
            self.addCleanup(patcher.stop)

    # --- fixture helpers --------------------------------------------------

    def _corpus(self, *, present: bool, shard: Path | None = None) -> Any:
        return corpus_registry(present=present, shard=shard)

    def _observe(self, **overrides: Any) -> None:
        """Store one observation the way a Q12 lane does, through 7.1's own writer."""

        fields: dict[str, Any] = {
            "source": "build",
            "observed_at": EPOCH,
            "build": BUILD_ROW,
            "applied_inventory_revision": 4,
        }
        fields.update(overrides)
        self.assertTrue(status_projection.record(**fields), "the projection write did not land")

    def _status(self, *, present: bool = True, shard: Path | None = None) -> dict[str, object]:
        with self._corpus(present=present, shard=shard), armed_funnel_seams():
            return status_module.status_read()

    def _codes(self, payload: dict[str, object]) -> list[str]:
        return [str(row["code"]) for row in payload["vector_data_warnings"]]  # type: ignore[index]

    def _row(self, payload: dict[str, object], code: str) -> dict[str, Any]:
        for row in payload["vector_data_warnings"]:  # type: ignore[union-attr]
            if row["code"] == code:
                return dict(row)
        raise AssertionError(f"{code} is not in {self._codes(payload)}")


class NoStartStatusRoutingTest(_RoutingCase):
    """The six named environment states. The claim is that the read behaves the same in all of them."""

    def test_absent_a_workspace_with_no_corpus_shard_answers_without_a_funnel(self) -> None:
        """Nothing built yet. The registry and the filesystem answer; no funnel is needed to hear them."""

        payload = self._status(present=False)

        self.assertEqual(payload["status"], "OK")
        self.assertEqual(payload["build"], {"state": "idle", "is_building": 0})
        self.assertIs(payload["observation"]["evaluated"], False)  # type: ignore[index]
        self.assertEqual(payload["observation"]["reason"], "no-corpus")  # type: ignore[index]
        self.assertEqual(self._codes(payload), [])

    def test_stopped_a_shard_whose_funnel_is_not_running_answers_from_the_projection(self) -> None:
        """The case that used to SPAWN one: a shard exists and nothing is listening for it."""

        self._observe()

        payload = self._status()

        self.assertEqual(payload["status"], "OK")
        self.assertEqual(payload["build"]["state"], "ready")  # type: ignore[index]
        self.assertIs(payload["observation"]["evaluated"], True)  # type: ignore[index]
        self.assertEqual(payload["observation"]["observed_at"], EPOCH)  # type: ignore[index]

    def test_starting_a_published_funnel_identity_is_not_a_shard_observation(self) -> None:
        """A funnel that has published its identity but recorded nothing yet is still unevaluated."""

        status_projection.record_funnel_identity(pid=4242, nonce="a" * 32, observed_at=LATER)

        payload = self._status()

        self.assertIs(payload["observation"]["evaluated"], False)  # type: ignore[index]
        self.assertEqual(payload["observation"]["reason"], "no-shard-observation")  # type: ignore[index]
        self.assertEqual(payload["build"], {"state": "not_evaluated", "is_building": None})

    def test_stale_an_old_observation_is_reported_with_its_age_rather_than_refreshed(self) -> None:
        """ARC-063 names "a timestamped stale projection" as a permitted report. This is it."""

        self._observe(observed_at=EPOCH)

        payload = self._status()

        observation = payload["observation"]  # type: ignore[index]
        self.assertEqual(observation["observed_at"], EPOCH)
        self.assertIsNotNone(observation["age_seconds"])
        self.assertGreaterEqual(int(observation["age_seconds"]), 0)

    def test_idle_a_running_funnel_is_neither_asked_nor_prolonged(self) -> None:
        """The prolong half of ARC-063, against a real ``FunnelService`` rather than a mock."""

        funnel = InProcessFunnel(self.root)
        self.addCleanup(funnel.close)
        self._observe()
        issued: list[str] = []

        def _record(corpus_id: str, op: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
            issued.append(op)
            return funnel.service.handle({"op": op, "args": args or {}, "protocol": FUNNEL_PROTOCOL})

        before = funnel.service.last_op
        with self._corpus(present=True, shard=funnel.path), \
                mock.patch.object(vector_store, "request", _record):
            payload = status_module.status_read()

        self.assertEqual(issued, [], "the routine status read issued a funnel operation")
        self.assertEqual(funnel.service.last_op, before, "the read moved the funnel's idle clock")
        self.assertEqual(payload["status"], "OK")

    def test_live_a_funnel_that_just_served_an_operation_is_still_not_prolonged(self) -> None:
        """A funnel mid-work must not have its idle clock refreshed by an unrelated status poll."""

        funnel = InProcessFunnel(self.root)
        self.addCleanup(funnel.close)
        self._observe()
        issued: list[str] = []

        def _record(corpus_id: str, op: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
            issued.append(op)
            return funnel.service.handle({"op": op, "args": args or {}, "protocol": FUNNEL_PROTOCOL})

        with mock.patch.object(vector_store, "request", _record):
            vector_store.status(CORPUS_ID)
        self.assertEqual(issued, ["vector/status"], "fixture precondition: the funnel served one op")
        served_at = funnel.service.last_op
        issued.clear()

        with self._corpus(present=True, shard=funnel.path), \
                mock.patch.object(vector_store, "request", _record):
            status_module.status_read()

        self.assertEqual(issued, [], "the routine status read issued a funnel operation")
        self.assertEqual(funnel.service.last_op, served_at, "the read moved the funnel's idle clock")


class ProjectedStatusPayloadTest(_RoutingCase):
    """What the projected payload is allowed to claim, and what it must refuse to claim."""

    def test_an_unobserved_shard_reports_not_evaluated_rather_than_idle(self) -> None:
        """ARC-063: no inferred clean state about data this read did not open. "idle" is that claim."""

        payload = self._status()

        self.assertEqual(payload["build"], {"state": "not_evaluated", "is_building": None})
        self.assertIsNone(payload["inventory"]["applied_revision"])  # type: ignore[index]
        self.assertIsNone(payload["inventory"]["maintenance_lag"])  # type: ignore[index]

    def test_the_build_block_is_reconstructed_field_for_field_from_the_observation(self) -> None:
        """The projection stores the ten build columns, so the block keeps its pre-7.2 key set."""

        self._observe()

        payload = self._status()

        self.assertEqual(payload["build"], {
            "state": "ready", "is_building": 0, "file_profile_id": "file-1",
            "line_profile_id": "line-1", "fenced_inventory_revision": 4,
            "expected_vector_count": 12, "committed_vector_count": 12,
            "lease_expires_at": None, "last_error_code": None, "updated_at": EPOCH,
        })

    def test_the_maintenance_lag_still_comes_out_signed_and_null_never_zero(self) -> None:
        """5.5's discipline survives the reroute: the arithmetic moved source, not meaning."""

        self._observe(applied_inventory_revision=2)
        self.control.set_revision(5)

        payload = self._status()

        self.assertEqual(payload["inventory"]["applied_revision"], 2)  # type: ignore[index]
        self.assertEqual(payload["inventory"]["maintenance_lag"], 3)  # type: ignore[index]

    def test_a_shard_ahead_of_control_keeps_its_negative_lag(self) -> None:
        """The restore-asymmetry case; clamping it to zero would hide the one state it exists to show."""

        self._observe(applied_inventory_revision=9)
        self.control.set_revision(5)

        self.assertEqual(self._status()["inventory"]["maintenance_lag"], -4)  # type: ignore[index]

    def test_the_observation_block_carries_the_summary_and_no_verdict(self) -> None:
        """The payload hands over ``observed_at`` and counts; it never reports a readiness word."""

        self._observe(warning_rows=[("vector-capacity-insufficient", "blocked"),
                                    ("vector-coverage-incomplete", "warning")])

        observation = self._status()["observation"]  # type: ignore[index]

        self.assertEqual(observation["warning_count"], 2)
        self.assertEqual(observation["blocked_warning_count"], 1)
        self.assertEqual(observation["warning_codes"],
                         ["vector-capacity-insufficient", "vector-coverage-incomplete"])
        for word in ("ready", "healthy", "ok", "degraded"):
            self.assertNotIn(word, observation)

    def test_no_absolute_path_credential_or_process_identity_reaches_the_payload(self) -> None:
        """The Q12 payload crosses a process boundary into the extension; a pid or token must not."""

        import json

        status_projection.record_funnel_identity(pid=4242, nonce="deadbeef" * 4, observed_at=LATER)
        self._observe()

        serialized = json.dumps(self._status())

        for secret in ("4242", "deadbeef", "funnel_pid", "nonce", str(self.root)):
            self.assertNotIn(secret, serialized)


class ProjectedStatusBellRowTest(_RoutingCase):
    """The one notification-centre row this task mints, and the states it may take."""

    def test_a_shard_nobody_has_observed_emits_one_row_naming_that(self) -> None:
        payload = self._status()

        self.assertEqual(self._codes(payload), [status_module.PROJECTED_STATUS_CODE])
        row = self._row(payload, status_module.PROJECTED_STATUS_CODE)
        self.assertEqual(row["state"], "warning")
        self.assertEqual(row["scope"], "repository")
        self.assertEqual(row["subject"], "never observed")
        self.assertTrue(row["checked_at"])

    def test_a_clean_observation_emits_no_row_at_all(self) -> None:
        """UIX-064: only a visible non-ready problem lights the badge, so a quiet corpus stays dark."""

        self._observe()

        self.assertEqual(self._codes(self._status()), [])

    def test_a_stored_blocked_condition_survives_as_one_blocked_row_naming_its_codes(self) -> None:
        """The projection keeps codes, not payloads, so the codes travel and no field is invented."""

        self._observe(warning_rows=[("vector-capacity-insufficient", "blocked"),
                                    ("vector-cleanup-pending", "warning")])

        row = self._row(self._status(), status_module.PROJECTED_STATUS_CODE)

        self.assertEqual(row["state"], "blocked")
        self.assertEqual(row["subject"], "vector-capacity-insufficient,vector-cleanup-pending")
        self.assertEqual(row["checked_at"], EPOCH, "the observation's time, never the read's")

    def test_a_stored_warning_only_condition_stays_a_warning(self) -> None:
        self._observe(warning_rows=[("vector-coverage-incomplete", "warning")])

        self.assertEqual(self._row(self._status(), status_module.PROJECTED_STATUS_CODE)["state"],
                         "warning")

    def test_the_blocked_stale_row_still_leads_the_bounded_batch(self) -> None:
        """5.5's ordering rule is unchanged: blocked inventory staleness leads, pending follows."""

        self._observe(build=(*BUILD_ROW[:4], 2, *BUILD_ROW[5:]), applied_inventory_revision=2)
        self.control.set_revision(5)

        self.assertEqual(self._codes(self._status())[:2],
                         ["vector-inventory-stale", "vector-maintenance-pending"])

    def test_the_new_code_is_declared_by_the_extension_reader_that_must_accept_it(self) -> None:
        """A code the allowlist rejects replaces EVERY genuine warning with one unavailable row.

        ``vectorDataWarnings.ts:64-77`` throws on an unknown code and ``normalizeVectorDataWarnings``
        catches for the whole batch (``:57-61``), so the engine and the allowlist must move together.
        Three files are coupled and all three are checked here, because the renderer's ``switch`` has
        no ``default`` and a union member with no case is a compile error rather than a runtime one.
        """

        root = Path(__file__).resolve().parents[2] / "extension" / "src"
        for relative in ("vectorDataWarnings.ts", "webview-conversation.d.ts",
                         "webview/vectorWarningRenderer.ts"):
            source = (root / relative).read_text(encoding="utf-8")
            self.assertIn(status_module.PROJECTED_STATUS_CODE, source, relative)


class LiveShardReadIsStillTheWriterPathTest(_RoutingCase):
    """``_shard_status_rows`` is the live read and must stay reachable — for the WRITER only.

    Deleting it would leave 7.1's ``project()`` with nothing to record, and re-deriving its SQL
    somewhere else would create the competing channel this design exists to remove.
    """

    def test_the_projection_writer_still_reads_the_shard_through_the_live_helper(self) -> None:
        funnel = InProcessFunnel(self.root)
        self.addCleanup(funnel.close)
        issued: list[str] = []

        def _record(corpus_id: str, op: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
            issued.append(op)
            return funnel.service.handle({"op": op, "args": args or {}, "protocol": FUNNEL_PROTOCOL})

        with self._corpus(present=True, shard=funnel.path), \
                mock.patch.object(vector_store, "funnel_is_live", return_value=True), \
                mock.patch.object(vector_store, "request", _record):
            self.assertTrue(status_projection.project(source="build", observed_at=LATER))

        self.assertEqual(issued, ["vector/status-projection"])
        self.assertEqual(status_projection.read()["observed_at"], LATER)

    def test_the_projection_writer_reads_nothing_when_no_funnel_already_answers(self) -> None:
        """7.1's rule, re-asserted from this side: ``project`` never starts one either."""

        with self._corpus(present=True), armed_funnel_seams(), \
                mock.patch.object(vector_store, "funnel_is_live", return_value=False):
            self.assertFalse(status_projection.project(source="build"))

        self.assertIs(status_projection.read()["evaluated"], False)
