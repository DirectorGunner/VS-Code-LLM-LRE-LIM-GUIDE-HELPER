"""Model-free Q12 status and structured Agent Kaizen Bell projections."""

from __future__ import annotations

import time
from typing import Any

from ..db import read_retry

#: The one condition this action reports about its OWN EVIDENCE rather than about the corpus: the
#: state below was observed at some earlier moment by whichever lane last held the shard, and this
#: read did not confirm it. Kept a module constant because three extension files must accept it in
#: lockstep (``vectorDataWarnings.ts`` allowlist, ``webview-conversation.d.ts`` union, and the
#: renderer's exhaustive switch), and a proof in ``tests/no_start_status_cases`` reads it from here.
PROJECTED_STATUS_CODE = "vector-status-stale"

#: The keys a Bell row tuple is projected onto, in the order the tuples carry them.
_WARNING_KEYS = (
    "code", "state", "scope", "profile_id", "expected_vector_count", "committed_vector_count",
    "required_free_bytes", "available_free_bytes", "projected_remaining_bytes", "lease_expires_at",
    "checked_at", "subject",
)


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())


def _shard_status_rows(limit: int) -> tuple[list[tuple[Any, ...]], tuple[Any, ...] | None, int | None]:
    """Warning + build rows and the maintenance watermark, through the corpus funnel (ARC-054).

    This is the LIVE read, and since task 7.2 it has exactly one caller:
    ``status_projection.project``, which runs only inside a lane that has just finished its own
    shard transaction and is therefore already holding the funnel it is about to describe. The
    routine status action no longer comes here — it answers from the control projection, because
    ARC-063 bars a status read from starting a stopped funnel **or prolonging a running one**, and
    every typed operation stamps ``FunnelService.last_op`` (``vector_funnel.py:520``, ``:530``),
    which is the value the idle sweep at ``:1314`` measures.

    A never-created shard yields no warnings and an idle build. A shard whose funnel cannot serve
    degrades to ONE blocked vector-funnel-unavailable warning row (UIX-063) instead of failing the
    whole read, so the observation the caller stores still records that the corpus was unreachable.

    ``last_applied_inventory_revision`` (task 5.3) rides the same request as the build row rather
    than a request of its own: since task 6.1 all three facts are one typed operation —
    ``vector/status-projection`` — so the single-trip property is enforced by the funnel rather than
    by this function remembering to join. The third element is ``None`` — never 0 — whenever the
    shard was not read, because "nothing pending" is a claim about data this read did not open.
    """
    from .. import vector_store
    from ..denials import KaizenDenied

    if not _corpus_shard_present():
        return [], None, None
    try:
        projection = vector_store.status_projection("code-vectors", limit=limit)
    except KaizenDenied:
        return [("vector-funnel-unavailable", "blocked", "repository", None, None, None,
                 None, None, None, None, _now())], None, None
    warning_rows = [tuple(warning) for warning in projection["warnings"]]
    build = projection["build"]
    if build is None:
        return warning_rows, None, None
    return warning_rows, tuple(build), projection["applied_revision"]


def _corpus_shard_present() -> bool:
    """Whether the corpus shard file exists at all — the registry and the filesystem, no funnel.

    This is the one shard fact a no-start read may still establish first-hand, and it is what keeps
    "nothing has been built" distinguishable from "something exists that nobody has looked at". The
    same probe backs ``integrity_report.derived_vector_plane``'s ``absent`` verdict.
    """
    from ..vector_registry import corpus_row, shard_file

    try:
        return bool(shard_file(corpus_row("code-vectors")).exists())
    except Exception:  # noqa: BLE001 -- an unreadable registry is "no shard we can name", not a fault
        return False


def status_read(limit: int = 16) -> dict[str, object]:
    """Read Q12 build/profile/capacity state and bounded structured Bell warnings.

    Every corpus fact here comes from task 7.1's ``code_vector_status_projection`` row, which the
    Q12 lanes write AFTER their shard transaction returns; the reranker leg and the inventory
    revision come from the control database directly. Nothing in this function reaches the funnel,
    because this is the read the extension polls (``healthProjection.ts:24``, ``:278-288``) and
    ARC-063 forbids a status read from starting a stopped funnel or prolonging a running one.

    What the reroute costs is detail, and the payload says so rather than inventing it back. The
    projection stores the ten build columns verbatim, so ``build`` and the two revision-comparison
    rows are unchanged; it stores the shard warnings as counts plus their distinct codes, so those
    become ONE aggregate row naming the codes instead of a row per condition. Reconstructing a row
    per code would have to invent the ``scope`` and ``state`` the projection did not keep, which is
    the inferred claim about unread data ARC-063 rules out — a summary that admits it is a summary
    is the honest form.
    """

    from . import status_projection

    bounded = max(1, min(int(limit), 16))
    observation = status_projection.read()
    present = _corpus_shard_present()
    evaluated = bool(observation.get("evaluated"))
    observed_at = observation.get("observed_at")
    summary: dict[str, Any] = dict(observation.get("warnings") or {})
    fields: dict[str, Any] = dict(observation.get("build") or {})
    # A stored observation whose ``state`` is NULL is a lane that reached the corpus and got no build
    # row back -- a funnel that could not serve is the usual way. That is not an idle build and not a
    # readable one, so the ten columns are dropped rather than reported as ten nulls.
    build = (tuple(fields.get(name) for name in status_projection.BUILD_FIELDS)
             if evaluated and fields.get("state") is not None else None)
    applied = observation.get("applied_inventory_revision") if evaluated else None

    def read(conn: Any) -> tuple[list[tuple[Any, ...]], tuple[Any, ...] | None]:
        reranker_rows = conn.execute(
            "SELECT 'vector-profile-failed','blocked','repository',profile_id,NULL,NULL,"
            "NULL,NULL,NULL,NULL,updated_at "
            "FROM code_vector_reranker_profiles WHERE state='failed' ORDER BY profile_id LIMIT ?",
            (bounded,),
        ).fetchall()
        revision = conn.execute(
            "SELECT inventory_revision,updated_at FROM verification_code_inventory_state WHERE state_id=1"
        ).fetchone()
        return list(reranker_rows), revision

    reranker_rows, revision = read_retry(read)
    stale_rows: list[tuple[Any, ...]] = []
    if build and build[4] is not None and revision and int(build[4]) != int(revision[0]):
        stale_rows.append((
            "vector-inventory-stale",
            "blocked",
            "repository",
            None,
            None,
            None,
            None,
            None,
            None,
            build[7],
            build[9],
        ))
    # Watermark lag: how far the shard's applied maintenance revision trails control (D-01, 5.5).
    # Deliberately NOT a denial anywhere — search already drops orphans and already fails closed on
    # changed source, so refusing a read for a pending sweep would turn a self-healing derived-state
    # lag into an outage of the primary read path. The signal is the row and the metadata; the read
    # keeps serving. Kept signed: a shard AHEAD of control is the restore-asymmetry condition, and
    # clamping it to zero would hide the one case the number exists to make visible.
    lag = None if applied is None or not revision else int(revision[0]) - applied
    pending_rows: list[tuple[Any, ...]] = []
    if lag is not None and lag > 0:
        pending_rows.append((
            "vector-maintenance-pending",
            # `warning`, never `blocked`: `blocked` is the Bell's word for "do not rely on this
            # data", and pending convergence says the opposite.
            "warning",
            "repository",
            None,
            None,
            None,
            None,
            None,
            None,
            None,
            revision[1],
            f"revision {int(revision[0])} applied {applied}",
        ))
    projected_rows = _projected_status_rows(observation, present=present, evaluated=evaluated,
                                            summary=summary)
    # Blocked before warning, matching the shard warning view's own ORDER BY. The projected row sits
    # where the live shard rows used to, so the leading pair a bounded batch shows is unchanged.
    merged = [*stale_rows, *pending_rows, *projected_rows, *reranker_rows][:bounded]
    warnings = [
        {key: value for key, value in zip(_WARNING_KEYS, row) if value is not None}
        for row in merged
    ]
    return {
        "status": "OK",
        "inventory": {
            "revision": int(revision[0]) if revision else 0,
            "updated_at": revision[1] if revision else None,
            # Null, not zero, whenever the shard was not read: ARC-063 bars reporting an inferred
            # clean state about data this read did not open.
            "applied_revision": applied,
            "maintenance_lag": lag,
        },
        # ARC-063's "timestamped stale projection", stated rather than implied: when the corpus was
        # last looked at, by which lane, and what that look counted. No readiness word appears here
        # and none is derivable from it — a caller that wants a verdict must go and measure one.
        "observation": {
            "evaluated": evaluated,
            "observed_at": observed_at,
            "age_seconds": observation.get("age_seconds"),
            "source": observation.get("source"),
            "reason": None if evaluated else ("no-corpus" if not present
                                              else observation.get("reason")),
            "shard_present": present,
            "rebuild_required": bool(observation.get("rebuild_required")),
            "warning_count": summary.get("count"),
            "blocked_warning_count": summary.get("blocked_count"),
            "warning_codes": list(summary.get("codes") or []),
        },
        "build": (
            dict(zip(status_projection.BUILD_FIELDS, build)) if build
            # `not_evaluated`, never `idle`, for a shard that exists and nobody has observed: "idle"
            # is a report about the build, and no build state was read. Only the absence of the
            # corpus file itself — established here without a funnel — justifies the idle answer.
            else {"state": "not_evaluated", "is_building": None} if present
            else {"state": "idle", "is_building": 0}
        ),
        "vector_data_warnings": warnings,
    }


def _projected_status_rows(observation: dict[str, Any], *, present: bool, evaluated: bool,
                           summary: dict[str, Any]) -> list[tuple[Any, ...]]:
    """At most one Bell row about the projection itself (UIX-063/UIX-064).

    Two conditions, one code. A corpus that exists and has never been observed would otherwise leave
    the notification centre showing nothing at all about a state nobody knows; and an observation
    that DID record conditions must keep reporting them, because they were really there the last
    time anyone looked. A corpus whose last observation was clean produces no row, which is what
    keeps the badge dark in the steady state — after the no-start rulings that state is a funnel
    that has idled out and a projection nobody has refreshed.

    ``checked_at`` is the OBSERVATION's time whenever there is one, never this read's: the row's
    whole content is that it describes an earlier moment.
    """

    if present and not evaluated:
        return [(PROJECTED_STATUS_CODE, "warning", "repository", None, None, None,
                 None, None, None, None, _now(), "never observed")]
    count = int(summary.get("count") or 0)
    if not evaluated or not count:
        return []
    blocked = int(summary.get("blocked_count") or 0)
    codes = ",".join(str(code) for code in (summary.get("codes") or ()))
    return [(PROJECTED_STATUS_CODE, "blocked" if blocked else "warning", "repository",
             None, None, None, None, None, None, None,
             observation.get("observed_at") or _now(), codes or None)]
