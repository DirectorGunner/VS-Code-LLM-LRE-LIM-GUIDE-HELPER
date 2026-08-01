"""The Q12 no-start status projection: shard facts, timestamped, in the control database (ARC-063).

Reading Q12 build state means opening the corpus shard, and only the corpus funnel may open it
(ARC-054), so every status read used to reach ``vector_store.request`` -- which spawns a funnel when
none answers (``vector_store.py:119``). ARC-063 forbids exactly that: automatic startup, status
reads, and interface polling must not start a stopped funnel or prolong a running one. The way out
is not a quieter read but a durable projection of what the last real read saw, written by the
operations that were already holding the shard.

Three rules shape this module, and each one is asserted in ``tests/status_projection_cases``:

**A row is a record, never a verdict.** There is no ``ready``, ``healthy``, or ``ok`` column and the
read helper returns no such key. ARC-063 bars reporting an inferred clean or degraded state about
data that was not read, and a stored boolean is how that inference gets made by accident -- it
outlives the observation that justified it and reads as current forever after. Callers get
``observed_at`` and ``age_seconds`` and draw their own conclusion.

**Writes trail their shard transaction and never fail it.** Each lane records only after its shard
transaction returns, so a crash between the two leaves the previous row with its previous, older
``observed_at`` -- explicitly stale rather than falsely fresh. Every write here is best-effort for
the same reason: a busy control database must not discard a completed shard transaction's result,
which is the inversion ARC-066 rules out. A failed projection write leaves a stale row, which is a
state this module's readers already handle.

**Nothing here starts a funnel.** ``project`` reads the shard only when ``funnel_is_live`` already
says one answers, and leaves the row untouched otherwise. ``read`` touches the control database
alone. The predicate is checked rather than trusted as permission: the window between the check and
the read is closed by the caller, which is a lane that has just finished shard work.

The shard read itself is ``status._shard_status_rows`` rather than a second pair of statements here.
That function is the corpus's one status channel; duplicating its SQL would create the competing
channel this design exists to remove, and the two copies would drift the first time a column moved.
"""

from __future__ import annotations

from typing import Any, Iterable, Sequence

from ..db import now, read_retry, write_tx

#: The one corpus Q12 owns. Kept a parameter rather than a constant in the signatures so the
#: evidence corpus can be projected the same way without a second module.
CORPUS_ID = "code-vectors"

TABLE = "code_vector_status_projection"

#: Which lane observed the state. Mirrors the table's own CHECK so a typo fails here, in Python,
#: rather than as an opaque constraint violation from inside a lane's cleanup path.
SOURCES: tuple[str, ...] = ("build", "promotion", "maintenance", "funnel", "reset")

#: The ten columns ``status._shard_status_rows`` returns as its build tuple, in its order.
BUILD_FIELDS: tuple[str, ...] = (
    "state", "is_building", "file_profile_id", "line_profile_id", "fenced_inventory_revision",
    "expected_vector_count", "committed_vector_count", "lease_expires_at", "last_error_code",
    "updated_at",
)

#: A recorded funnel identity older than the daemon's own idle timeout cannot describe a live
#: process: a funnel unused for that long has already exited. Deliberately the same number as
#: ``vector_funnel.DEFAULT_IDLE_SECONDS`` rather than a second tunable. It is copied rather than
#: imported because ``read`` is the hot path 7.2 routes every status poll through and
#: ``vector_funnel`` is the heaviest module in the package; the copy is pinned equal by
#: ``tests/status_projection_cases/projection.py`` so the two cannot drift apart unnoticed.
_IDLE_SECONDS = 300.0

_UPSERT = (
    f'INSERT INTO "{TABLE}" (corpus_id, build_state, is_building, file_profile_id, line_profile_id,'
    " fenced_inventory_revision, applied_inventory_revision, expected_vector_count,"
    " committed_vector_count, lease_expires_at, last_error_code, build_updated_at, warning_count,"
    " blocked_warning_count, warning_codes, rebuild_required, observed_at, source, updated_at)"
    " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,COALESCE(?,0),?,?,?)"
    " ON CONFLICT(corpus_id) DO UPDATE SET"
    " build_state=excluded.build_state, is_building=excluded.is_building,"
    " file_profile_id=excluded.file_profile_id, line_profile_id=excluded.line_profile_id,"
    " fenced_inventory_revision=excluded.fenced_inventory_revision,"
    " applied_inventory_revision=excluded.applied_inventory_revision,"
    " expected_vector_count=excluded.expected_vector_count,"
    " committed_vector_count=excluded.committed_vector_count,"
    " lease_expires_at=excluded.lease_expires_at, last_error_code=excluded.last_error_code,"
    " build_updated_at=excluded.build_updated_at,"
    " warning_count=excluded.warning_count, blocked_warning_count=excluded.blocked_warning_count,"
    " warning_codes=excluded.warning_codes,"
    # A lane that does not know whether a rebuild is required must not clear the flag by omission:
    # NULL means "no statement", and the stored value survives.
    f' rebuild_required=COALESCE(?, "{TABLE}".rebuild_required),'
    " observed_at=excluded.observed_at, source=excluded.source, updated_at=excluded.updated_at"
)

# Deliberately does NOT set `observed_at`: a funnel identity is not an observation of shard state,
# and stamping that column would make a row nobody projected read as `evaluated`.
_IDENTITY_UPSERT = (
    f'INSERT INTO "{TABLE}" (corpus_id, funnel_pid, funnel_nonce, funnel_observed_at,'
    " source, updated_at) VALUES (?,?,?,?,'funnel',?)"
    " ON CONFLICT(corpus_id) DO UPDATE SET funnel_pid=excluded.funnel_pid,"
    " funnel_nonce=excluded.funnel_nonce, funnel_observed_at=excluded.funnel_observed_at,"
    " updated_at=excluded.updated_at"
)

_SELECT = (
    "SELECT build_state, is_building, file_profile_id, line_profile_id, fenced_inventory_revision,"
    " applied_inventory_revision, expected_vector_count, committed_vector_count, lease_expires_at,"
    " last_error_code, build_updated_at, warning_count, blocked_warning_count, warning_codes,"
    " rebuild_required, funnel_pid, funnel_nonce, funnel_observed_at, observed_at, source, updated_at"
    f' FROM "{TABLE}" WHERE corpus_id = ?'
)


def _int_or_none(value: Any) -> int | None:
    return None if value is None else int(value)


def _summarize(warning_rows: Iterable[Sequence[Any]] | None) -> tuple[int, int, str | None]:
    """Counts and the distinct codes, never the payloads.

    The Q12 warning vocabulary is a closed set (``extension/src/vectorDataWarnings.ts``), so the
    joined code list is bounded by the vocabulary rather than by the repository's size. The counts
    are over the bounded sample the status read returned, not a corpus-wide total; the sample bound
    is the caller's ``limit`` and is the same one the live read has always reported.
    """

    rows = list(warning_rows or ())
    blocked = sum(1 for row in rows if len(row) > 1 and str(row[1]) == "blocked")
    codes = sorted({str(row[0]) for row in rows if row})
    return len(rows), blocked, (",".join(codes) or None)


def _elapsed_seconds(stamp: str | None, reference: str) -> int | None:
    """Whole seconds between two ISO-8601 stamps, or None when either cannot be parsed.

    None rather than 0 for an unparseable stamp: "age zero" is a claim about freshness, and a stamp
    this module cannot read supports no claim in either direction.
    """

    from datetime import datetime

    if not stamp:
        return None
    try:
        first = datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
        second = datetime.fromisoformat(str(reference).replace("Z", "+00:00"))
    except ValueError:
        return None
    if (first.tzinfo is None) != (second.tzinfo is None):
        return None
    return int((second - first).total_seconds())


def record(
    corpus_id: str = CORPUS_ID,
    *,
    source: str,
    observed_at: str | None = None,
    build: Sequence[Any] | None = None,
    applied_inventory_revision: int | None = None,
    warning_rows: Iterable[Sequence[Any]] | None = None,
    rebuild_required: bool | None = None,
) -> bool:
    """Store one observation of a corpus's shard state. Best-effort; returns whether it landed.

    ``build`` is the ten-column tuple ``status._shard_status_rows`` returns, passed through rather
    than re-derived so the projection and the live read can never disagree about a column's meaning.
    ``None`` means the shard was not read, and every build column is then stored NULL -- an unread
    shard reports nothing, not an idle one.

    ``rebuild_required`` is tri-state on purpose: ``None`` leaves whatever the flag already said,
    because a lane that does not evaluate the question must not answer it by omission.
    """

    if source not in SOURCES:
        raise ValueError(f"unknown status projection source {source!r}")
    stamp = observed_at or now()
    # Padded rather than indexed blindly: one call site is a ``finally`` block, and an IndexError
    # raised there would replace the real exception the lane was already carrying.
    fields = list(build or ())[:len(BUILD_FIELDS)]
    fields += [None] * (len(BUILD_FIELDS) - len(fields))
    count, blocked, codes = _summarize(warning_rows)
    flag = None if rebuild_required is None else int(bool(rebuild_required))
    params = (
        corpus_id,
        None if fields[0] is None else str(fields[0]),
        None if fields[1] is None else int(bool(fields[1])),
        fields[2], fields[3],
        _int_or_none(fields[4]),
        _int_or_none(applied_inventory_revision),
        _int_or_none(fields[5]), _int_or_none(fields[6]),
        fields[7], fields[8], fields[9],
        count, blocked, codes,
        flag,
        stamp, source, now(),
        flag,
    )
    return _write(lambda conn, _attempt: conn.execute(_UPSERT, params))


def record_funnel_identity(
    corpus_id: str = CORPUS_ID,
    *,
    pid: int | None,
    nonce: str | None,
    observed_at: str | None = None,
) -> bool:
    """Record (or clear, with ``pid=None``) the last KNOWN funnel process identity.

    This is evidence an operator reads, never permission the engine acts on. Adoption and
    termination decide on the funnel's lifetime lock and its published identity file
    (``vector_store.funnel_is_live``, ``vector_funnel._claim_lifetime_lock``); a stored pid is a
    fact about the past, and a pid is reused by the operating system, so acting on this row could
    kill an unrelated process. ``read`` therefore returns it under ``authoritative: False``
    unconditionally, whatever its age.
    """

    stamp = observed_at or now()
    params = (corpus_id, _int_or_none(pid), nonce, stamp, now())
    return _write(lambda conn, _attempt: conn.execute(_IDENTITY_UPSERT, params))


def flag_rebuild_required(corpus_id: str = CORPUS_ID, value: bool = True,
                          *, conn: Any = None) -> bool:
    """Set the rebuild flag alone, for a lane that knows that fact and no other.

    Like the identity write, this leaves ``observed_at`` untouched: "a rebuild is outstanding" is
    not an observation of shard state, and a row carrying only this flag must still read as
    unevaluated.
    """

    flag = int(bool(value))
    written = now()
    return _write(lambda handle, _attempt: handle.execute(
        f'INSERT INTO "{TABLE}" (corpus_id, rebuild_required, source, updated_at)'
        " VALUES (?,?,'reset',?)"
        " ON CONFLICT(corpus_id) DO UPDATE SET rebuild_required=?, updated_at=?",
        (corpus_id, flag, written, flag, written),
    ), conn=conn)


def clear(corpus_id: str = CORPUS_ID, *, conn: Any = None) -> bool:
    """Drop the row entirely. A reset invalidates the observation, and a stale row would outlive it.

    Deleting rather than zeroing: a row saying "idle, no warnings" from before a reset is a claim
    about a corpus that no longer exists in that shape, and ``no row`` is the one honest answer.
    """

    return _write(lambda handle, _attempt: handle.execute(
        f'DELETE FROM "{TABLE}" WHERE corpus_id = ?', (corpus_id,)), conn=conn)


def project(corpus_id: str = CORPUS_ID, *, source: str, observed_at: str | None = None,
            rebuild_required: bool | None = None, limit: int = 16) -> bool:
    """Read the shard through an ALREADY-LIVE funnel and store what it returned.

    Returns False without writing when no funnel answers. That is the ARC-063 behaviour: the row
    keeps its previous, older ``observed_at`` and is explicitly stale, which is strictly better than
    either starting a daemon to refresh a status row or writing a fresher timestamp over an
    observation nobody made.

    Called by a lane that has just completed shard work, so the funnel it checks for is the one the
    lane was itself using. The check-then-read window exists but is closed by that ordering; a
    caller with no shard transaction behind it must use ``read``, not this.
    """

    from .. import vector_store
    from . import status

    if not vector_store.funnel_is_live(corpus_id):
        return False
    try:
        warning_rows, build, applied = status._shard_status_rows(limit)
    except Exception:  # noqa: BLE001 -- a shard that stopped answering leaves the row stale, not wrong
        return False
    return record(corpus_id, source=source, observed_at=observed_at, build=build,
                  applied_inventory_revision=applied, warning_rows=warning_rows,
                  rebuild_required=rebuild_required)


def read(corpus_id: str = CORPUS_ID) -> dict[str, Any]:
    """The projected state, with its age, and no verdict of any kind.

    ``evaluated`` false with a ``reason`` is the answer for a corpus nobody has projected yet --
    the same shape ``schema_difference.unevaluated`` uses for a catalogue a scan could not read, and
    for the same rule: no claim, in either direction, about data this process did not open.
    """

    row = read_retry(lambda conn: conn.execute(_SELECT, (corpus_id,)).fetchone())
    reference = now()
    if row is None:
        return {
            "corpus_id": corpus_id,
            "evaluated": False,
            "observed_at": None,
            "age_seconds": None,
            "reason": "no-projection-row",
            "rebuild_required": False,
            "funnel_identity": _identity(None, None, None, reference),
        }
    payload: dict[str, Any] = {
        "corpus_id": corpus_id,
        # Derived from the shard stamp and nothing else. A row written by the funnel lane or by the
        # rebuild flag alone carries no shard observation, and reporting it as evaluated would be
        # exactly the inferred state ARC-063 rules out.
        "evaluated": row[18] is not None,
        "observed_at": row[18],
        "age_seconds": _elapsed_seconds(row[18], reference),
        "source": row[19],
        "updated_at": row[20],
        "rebuild_required": bool(row[14]),
        "funnel_identity": _identity(row[15], row[16], row[17], reference),
    }
    if row[18] is None:
        payload["reason"] = "no-shard-observation"
        return payload
    payload["build"] = dict(zip(BUILD_FIELDS, (row[0], row[1], row[2], row[3], row[4],
                                               row[6], row[7], row[8], row[9], row[10])))
    payload["applied_inventory_revision"] = _int_or_none(row[5])
    payload["warnings"] = {
        "count": int(row[11]),
        "blocked_count": int(row[12]),
        "codes": [code for code in str(row[13] or "").split(",") if code],
    }
    return payload


def _identity(pid: Any, nonce: Any, observed_at: Any, reference: str) -> dict[str, Any]:
    """The last known funnel identity, always flagged non-authoritative.

    ``authoritative`` is a constant False rather than a computed field. Making it depend on age
    would invite a caller to read "fresh" as "safe to adopt or kill", and freshness is not that:
    only the lifetime lock and the published identity file say which process holds the shard.
    """

    age = _elapsed_seconds(observed_at, reference)
    return {
        "pid": _int_or_none(pid),
        "nonce": nonce,
        "observed_at": observed_at,
        "age_seconds": age,
        # An unparseable or absent stamp counts as stale: an identity with no readable time behind
        # it supports no freshness claim, and stale is the fail-safe direction for this field.
        "stale": age is None or age > _IDLE_SECONDS,
        "authoritative": False,
    }


def _write(operation: Any, *, conn: Any = None) -> bool:
    """Run one control-plane write, absorbing every fault into a False.

    The projection trails an operation that has already committed its real work. Raising here would
    let a bookkeeping fault -- a busy control database, a torn-down test plane -- discard that work
    or turn a successful Q12 lane into a denial. The cost of absorbing it is a stale row, which is a
    state every reader of this table already has to handle.

    ``conn`` runs the statement on a caller's OPEN transaction instead of opening one. A caller
    already inside ``write_tx`` -- the legacy corpus reset is the one such caller -- would otherwise
    have this module open a second connection to the same control database and block on its own
    lock. Passing the handle also makes the projection change part of that caller's transaction,
    which is what a reset needs: the row must not survive a reset that rolled back.
    """

    try:
        if conn is not None:
            operation(conn, 1)
        else:
            write_tx(operation)
    except Exception:  # noqa: BLE001 -- see the docstring; a stale row is the designed degrade
        return False
    return True


__all__ = [
    "BUILD_FIELDS",
    "CORPUS_ID",
    "SOURCES",
    "TABLE",
    "clear",
    "flag_rebuild_required",
    "project",
    "read",
    "record",
    "record_funnel_identity",
]
