"""Proof for plan task 5.5: watermark lag is surfaced, and nothing is denied for it.

D-01 ruled the pending-maintenance question twice, in opposite directions, and both halves are
proved here:

- **Surface it.** ``inventory_revision`` minus the shard's ``last_applied_inventory_revision``
  (task 5.3) is the operator's only view of a sweep that has not run yet, so it rides the Q12 status
  payload as metadata and the notification centre as at most one row.
- **Deny nothing for it.** A maintenance-pending denial would turn a self-healing derived-state lag
  into an outage of the primary read path. The absence is an actual assertion here rather than an
  unstated intention, because a later task adding one would otherwise break no test.

Two facts decide the shape rather than taste:

- The lag row is ``warning``, never ``blocked``. The two rendered states are the only ones the Bell
  understands, and ``blocked`` is what ``vector-inventory-stale`` uses to say "do not rely on this
  data". Pending convergence says the opposite — search still serves — so it must not borrow that
  word.
- The watermark costs the corpus funnel nothing. ARC-063 bars a status read from starting or
  prolonging a funnel, so the round-trip count is asserted rather than assumed.

**Task 7.2 moved where the number comes from, not what it means.** Until 7.2 the status action read
the watermark live, on the same typed ``vector/status-projection`` request that carried the build row
— one trip, but a trip, and every served op stamps ``FunnelService.last_op`` (``vector_funnel.py:520``,
``:530``), which is what the idle sweep at ``:1314`` measures. So the extension's 60-second poll of
that action kept a 300-second funnel alive forever. The lag now comes from task 7.1's control
projection, which the lanes write after their own shard transactions. Every case below therefore
seeds the projection through the REAL writer path — the same typed request, issued by the lane that
is already holding the funnel — and then reads it with every funnel seam armed to raise. The
arithmetic, the row, its state, its ordering, and the null-never-zero discipline are unchanged; the
round-trip assertion got strictly stronger, from "exactly one" to "exactly one to write, none to
read".

An unread shard reports ``None`` and no row, never ``0``: ARC-063 forbids reporting an inferred
clean state about data that was not read, and "lag 0" is exactly that claim.
"""

from __future__ import annotations

import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

from kaizen_components import vector_store
from kaizen_components.code_vectors import status as status_module
from kaizen_components.code_vectors import status_projection
from kaizen_components.denials import KaizenDenied
from tests._fixture_isolation import assert_no_violations, clear_violations, temp_test_root
from tests.no_start_status_cases.routing import (
    ControlPlane,
    armed_funnel_seams,
    corpus_registry,
)
from tests.vector_atomicity_cases.support import EPOCH, InProcessFunnel

PENDING_CODE = "vector-maintenance-pending"
STALE_CODE = "vector-inventory-stale"
WATERMARK_TABLE = "code_vector_maintenance_state"
BUILD_VIEW = "code_vector_build_status_view"
WARNING_VIEW = "code_vector_warning_view"
CONTROL_STAMP = "2026-07-31T00:00:00+00:00"

# `state, is_building, file_profile_id, line_profile_id, fenced_inventory_revision,
#  expected, committed, lease_expires_at, last_error_code, updated_at` — the ten build-view columns
# the status action already read, before the applied revision this task appends to them.
BUILD_COLUMNS = ("ready", 0, "file-1", "line-1", None, 1, 1, None, None, EPOCH)


class _FakeShard:
    """The corpus funnel's typed status answer, and a record of every op it was asked for.

    The eleventh element of ``build`` is the watermark, exactly as ``vector/status-projection``
    returns it: the fixtures below still describe one row, so the "no extra round trip" property
    stays visible in the fixture rather than hidden behind two independent fields.
    """

    def __init__(self, *, build: tuple[Any, ...] | None,
                 warnings: list[tuple[Any, ...]] | None = None) -> None:
        self.build = build
        self.warnings = list(warnings or [])
        self.ops: list[str] = []

    def request(self, corpus_id: str, op: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
        from kaizen_components import vector_funnel

        self.ops.append(op)
        if op != "vector/status-projection":
            raise AssertionError(f"the projection writer issued an unexpected funnel op: {op}")
        if (args or {}).get("schema") != vector_funnel.READ_SCHEMA_VERSION:
            raise AssertionError("the projection writer did not carry the typed read schema version")
        build = self.build
        return {
            "status": "OK",
            "warning_columns": list(vector_funnel.WARNING_COLUMNS),
            "build_columns": list(vector_funnel.BUILD_STATUS_COLUMNS),
            "warnings": [list(row) for row in self.warnings],
            "build": None if build is None else list(build[:10]),
            "applied_revision": (None if build is None or build[10] is None else int(build[10])),
        }


class _DeniedShard:
    def __init__(self) -> None:
        self.ops: list[str] = []

    def request(self, corpus_id: str, op: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
        self.ops.append(op)
        raise KaizenDenied("DENIED_VECTOR_FUNNEL_UNAVAILABLE", {}, exit_code=1)


class _LagCase(unittest.TestCase):
    """A guarded root, one real control database, and the two db seams bound to it.

    ``ControlPlane``, ``corpus_registry`` and ``armed_funnel_seams`` are imported from the 7.2 proof
    module rather than copied: the two suites must agree about what "no funnel was touched" means,
    and two definitions would drift.
    """

    def setUp(self) -> None:
        clear_violations()
        self.addCleanup(assert_no_violations)
        root = temp_test_root("kaizen-watermark-lag-")
        self.root = root.__enter__()
        self.addCleanup(root.__exit__, None, None, None)
        self.control = ControlPlane(self.root, revision=0)
        self.addCleanup(self.control.close)
        for module, name, target in (
            (status_module, "read_retry", self.control.read_retry),
            (status_projection, "read_retry", self.control.read_retry),
            (status_projection, "write_tx", self.control.write_tx),
        ):
            patcher = patch.object(module, name, target)
            patcher.start()
            self.addCleanup(patcher.stop)

    def _project(self, shard: Any, *, present: bool = True) -> None:
        """Seed the projection the way a Q12 lane does: through the funnel it is already holding."""

        with corpus_registry(present=present), \
                patch.object(vector_store, "funnel_is_live", return_value=True), \
                patch.object(vector_store, "request", shard.request):
            status_projection.project(source="build", observed_at=EPOCH)

    def _read(self, *, revision: int, present: bool = True) -> dict[str, object]:
        """``status_read`` with the control revision set and every funnel seam armed to raise."""

        self.control.set_revision(revision)
        with corpus_registry(present=present), armed_funnel_seams():
            return status_module.status_read()

    def _status(self, shard: Any, *, revision: int, present: bool = True) -> dict[str, object]:
        self._project(shard, present=present)
        return self._read(revision=revision, present=present)


def _codes(payload: dict[str, object]) -> list[str]:
    return [str(row["code"]) for row in payload["vector_data_warnings"]]  # type: ignore[index]


def _row(payload: dict[str, object], code: str) -> dict[str, Any]:
    for row in payload["vector_data_warnings"]:  # type: ignore[union-attr]
        if row["code"] == code:
            return dict(row)
    raise AssertionError(f"{code} is not in {_codes(payload)}")


class WatermarkLagStatusTest(_LagCase):
    """The status payload's own account of pending convergence."""

    def test_a_shard_behind_the_control_revision_reports_the_lag_as_metadata(self) -> None:
        """The number D-01 names: ``inventory_revision`` minus ``last_applied_inventory_revision``."""

        payload = self._status(_FakeShard(build=(*BUILD_COLUMNS, 2)), revision=5)

        self.assertEqual(payload["status"], "OK")
        self.assertEqual(payload["inventory"], {
            "revision": 5,
            "updated_at": CONTROL_STAMP,
            "applied_revision": 2,
            "maintenance_lag": 3,
        })

    def test_a_converged_shard_reports_zero_lag_and_raises_no_row(self) -> None:
        """The whole point of the watermark is that a converged corpus is quiet."""

        payload = self._status(_FakeShard(build=(*BUILD_COLUMNS, 5)), revision=5)

        self.assertEqual(payload["inventory"]["applied_revision"], 5)  # type: ignore[index]
        self.assertEqual(payload["inventory"]["maintenance_lag"], 0)  # type: ignore[index]
        self.assertNotIn(PENDING_CODE, _codes(payload))

    def test_an_unread_shard_reports_null_lag_rather_than_a_clean_zero(self) -> None:
        """ARC-063: no inferred clean state about data that was not read.

        The lane that projected could not reach its own funnel, so what it stored is the
        unavailability and nothing else. The read reports that verbatim rather than filling in a
        zero, and the projected-status row carries the code the observation actually held.
        """

        payload = self._status(_DeniedShard(), revision=5)

        self.assertIsNone(payload["inventory"]["applied_revision"])  # type: ignore[index]
        self.assertIsNone(payload["inventory"]["maintenance_lag"])  # type: ignore[index]
        self.assertEqual(_codes(payload), [status_module.PROJECTED_STATUS_CODE])
        self.assertEqual(_row(payload, status_module.PROJECTED_STATUS_CODE)["subject"],
                         "vector-funnel-unavailable")

    def test_a_workspace_with_no_shard_at_all_claims_nothing_about_a_sweep(self) -> None:
        """No corpus file means no watermark was read, which is not the same as no lag."""

        payload = self._read(revision=5, present=False)

        self.assertIsNone(payload["inventory"]["maintenance_lag"])  # type: ignore[index]
        self.assertEqual(_codes(payload), [])


class WatermarkLagBellRowTest(_LagCase):
    """The one notification-centre row, and the words it is allowed to use."""

    def test_pending_convergence_emits_exactly_one_row_naming_both_revisions(self) -> None:
        payload = self._status(_FakeShard(build=(*BUILD_COLUMNS, 2)), revision=5)

        self.assertEqual(_codes(payload).count(PENDING_CODE), 1)
        row = _row(payload, PENDING_CODE)
        self.assertEqual(row["scope"], "repository")
        self.assertEqual(row["subject"], "revision 5 applied 2")
        self.assertTrue(row["checked_at"])

    def test_the_row_is_a_warning_because_search_keeps_serving(self) -> None:
        """``blocked`` is the Bell's word for "do not rely on this data" — D-01 rules the opposite."""

        payload = self._status(_FakeShard(build=(*BUILD_COLUMNS, 2)), revision=5)

        self.assertEqual(_row(payload, PENDING_CODE)["state"], "warning")

    def test_the_blocked_stale_row_still_leads_the_bounded_batch(self) -> None:
        """One audit trips both conditions; the shard's own view orders blocked first, so this must too."""

        build = (*BUILD_COLUMNS[:4], 2, *BUILD_COLUMNS[5:], 2)
        payload = self._status(_FakeShard(build=build), revision=5)

        self.assertEqual(_codes(payload)[:2], [STALE_CODE, PENDING_CODE])


class WatermarkLagFunnelCostTest(_LagCase):
    """ARC-063: a status read must not start a funnel, nor prolong one it found running."""

    def test_the_routine_read_costs_the_funnel_nothing_at_all(self) -> None:
        """After 7.2 the number reaches the payload without a single shard round trip."""

        shard = _FakeShard(build=(*BUILD_COLUMNS, 2))
        self._project(shard)
        self.assertEqual(shard.ops, ["vector/status-projection"], "the WRITER's one trip")
        shard.ops.clear()

        payload = self._read(revision=5)

        self.assertEqual(shard.ops, [], "the routine read issued a funnel operation")
        self.assertEqual(payload["inventory"]["applied_revision"], 2)  # type: ignore[index]

    def test_the_lag_costs_the_writer_no_additional_shard_round_trip(self) -> None:
        """The watermark rides the one typed request that already carries the build row."""

        shard = _FakeShard(build=(*BUILD_COLUMNS, 2))
        payload = self._status(shard, revision=5)

        self.assertEqual(shard.ops, ["vector/status-projection"])
        self.assertEqual(payload["inventory"]["applied_revision"], 2)  # type: ignore[index]

    def test_the_funnel_answers_the_warning_rows_on_that_same_request(self) -> None:
        """Three facts, one trip: a second op for the warnings would prolong the funnel again."""

        shard = _FakeShard(build=(*BUILD_COLUMNS, 2), warnings=[
            ("vector-profile-failed", "blocked", "file", "file-1", 1, 0,
             None, None, None, None, EPOCH),
        ])
        payload = self._status(shard, revision=5)

        self.assertEqual(shard.ops, ["vector/status-projection"])
        # The projection keeps codes rather than payloads, so the condition travels on the one
        # aggregate row instead of a row of its own; the fact is preserved, the invented fields are not.
        self.assertEqual(_row(payload, status_module.PROJECTED_STATUS_CODE)["subject"],
                         "vector-profile-failed")


class WatermarkLagShardTest(_LagCase):
    """The same route against a real shard, through the real funnel whitelist gate.

    The fake-funnel cases above cannot see a mistyped join, a column that does not exist, or an
    argument the typed op refuses. This one can, because ``InProcessFunnel`` is a real
    ``FunnelService`` over a throwaway corpus file. It also proves the whole 7.2 route end to end:
    the writer reads the real shard, the reader reads the control projection, and the number that
    comes out is the one the shard actually holds.
    """

    def setUp(self) -> None:
        super().setUp()
        self.funnel = InProcessFunnel(self.root)
        self.addCleanup(self.funnel.close)

    def _live(self, revision: int) -> dict[str, object]:
        with corpus_registry(shard=self.funnel.path), self.funnel.wired(), \
                patch.object(vector_store, "funnel_is_live", return_value=True):
            status_projection.project(source="build", observed_at=EPOCH)
        return self._read(revision=revision)

    def test_the_seeded_watermark_reaches_the_status_payload_through_the_projection(self) -> None:
        """A fresh shard seeds at 0 (5.3 D4), so a repository at revision 4 is four behind."""

        payload = self._live(4)

        self.assertEqual(payload["status"], "OK")
        self.assertEqual(payload["inventory"]["applied_revision"], 0)  # type: ignore[index]
        self.assertEqual(payload["inventory"]["maintenance_lag"], 4)  # type: ignore[index]
        self.assertIn(PENDING_CODE, _codes(payload))

    def test_advancing_the_watermark_clears_the_row_on_the_next_read(self) -> None:
        """Self-healing is the property the ruling rests on, so it is proved rather than argued."""

        self.assertIn(PENDING_CODE, _codes(self._live(4)))
        self.funnel.execute(
            f"UPDATE {WATERMARK_TABLE} SET last_applied_inventory_revision=?, updated_at=? "
            "WHERE state_id=1",
            (4, EPOCH),
        )
        payload = self._live(4)

        self.assertEqual(payload["inventory"]["maintenance_lag"], 0)  # type: ignore[index]
        self.assertNotIn(PENDING_CODE, _codes(payload))

    def test_a_shard_the_projection_has_not_seen_since_it_moved_reports_the_older_number(self) -> None:
        """ARC-063's "timestamped stale projection", against a shard that really did move.

        The watermark advances with no lane projecting afterwards, so the read keeps reporting what
        was last observed — and says when that was — rather than opening the shard to find out.
        """

        stale = self._live(4)
        self.assertEqual(stale["inventory"]["applied_revision"], 0)  # type: ignore[index]
        self.funnel.execute(
            f"UPDATE {WATERMARK_TABLE} SET last_applied_inventory_revision=?, updated_at=? "
            "WHERE state_id=1",
            (4, EPOCH),
        )

        payload = self._read(revision=4)

        self.assertEqual(payload["inventory"]["applied_revision"], 0, "the OBSERVED number, not the live one")
        self.assertEqual(payload["observation"]["observed_at"], EPOCH)  # type: ignore[index]


class MaintenancePendingDenialAbsenceTest(_LagCase):
    """D-01's negative half, asserted so that adding a denial later breaks a test.

    This is a REGRESSION GUARD, not failing-first evidence: it passes at the baseline because no
    such denial exists yet. It is here because the ruling's whole content is that none may appear,
    and an unasserted absence is indistinguishable from an oversight.
    """

    def _source(self, relative: str) -> str:
        root = Path(__file__).resolve().parents[2]
        return (root / relative).read_text(encoding="utf-8")

    def test_search_consults_no_maintenance_watermark(self) -> None:
        """Search must not read the watermark at all — the read is the first step of a denial."""

        source = self._source("kaizen_components/code_vectors/search.py")
        for needle in (WATERMARK_TABLE, "last_applied_inventory_revision"):
            self.assertNotIn(needle, source)

    def test_no_maintenance_pending_denial_code_exists_in_the_vector_lane(self) -> None:
        """No ``DENIED_*`` name in the Q12 lane may be about pending maintenance."""

        root = Path(__file__).resolve().parents[2] / "kaizen_components" / "code_vectors"
        offenders = [
            f"{path.name}:{number}"
            for path in sorted(root.glob("*.py"))
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
            if "DENIED_" in line and "MAINTENANCE" in line
        ]
        self.assertEqual(offenders, [])

    def test_pending_convergence_leaves_the_status_read_successful(self) -> None:
        """The surface is metadata: a lagging shard still answers ``OK`` with its build state."""

        payload = self._status(_FakeShard(build=(*BUILD_COLUMNS, 0)), revision=9)

        self.assertEqual(payload["status"], "OK")
        self.assertEqual(payload["build"]["state"], "ready")  # type: ignore[index]
        self.assertEqual(payload["inventory"]["maintenance_lag"], 9)  # type: ignore[index]
