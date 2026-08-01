"""Q12 shard maintenance for stale Q11 inventory references.

Two paths, and the difference between them is the whole design (D-01). ``apply_shard_maintenance``
applies the effects one Q11 reconcile collected — vector/status invalidation, the build-control
interrupt marker, and the profile-count refresh — through the code-vectors funnel (ARC-054). It is
the opportunistic FAST PATH and it is allowed to be lost: a never-created shard is a clean skip, and
a funnel failure degrades to a warning string the audit payload surfaces rather than failing the
audit.

``reconcile_derived`` is the AUTHORITY. It consults no event, no outbox and no in-memory effect —
only the control database (ARC-024) and the shard — so every effect class stays re-derivable across
a crash, an abandoned apply, and an asymmetric restore, which is exactly what a durable event log
cannot promise. Its frequency is bounded by the shard-side watermark and its payload by 3.6's paged
id enumeration.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Iterable, Iterator

from . import status_projection
from ..denials import KaizenDenied

_CORPUS = "code-vectors"
# (storage, payload table) per scope, in the order ``vector/id-page`` selects them.
_LINE_PAGE_TABLES = (("float32", "code_vector_line_f32"), ("float64", "code_vector_line_f64"))
_FILE_PAGE_TABLES = (("float32", "code_vector_file_f32"), ("float64", "code_vector_file_f64"))
# File-status states that make a file ineligible for a vector. A tuple of names rather than a SQL
# fragment since task 6.1: the typed file-status page validates each name against the shard schema's
# own vocabulary and emits the placeholder run itself, so no state literal is interpolated anywhere.
_BLOCKED_STATE_NAMES = ("ineligible_empty", "blocked_context", "blocked_resource", "failed")
_ID_CHUNK = 200
_STATEMENT_BATCH = 100
# Status rows are wider than bare ids, so this sweep asks for a smaller page than the funnel's own
# frame-derived cap. It can only ever ask for FEWER rows: ``vector/file-status-page`` clamps to
# ``vector_funnel.FILE_STATUS_ROWS`` regardless, so no caller can page a response the transport
# would refuse.
_STATUS_PAGE_ROWS = 4096

# The two CONTROL-database statements this module still owns. Every shard statement moved into the
# funnel with plan task 6.2: the typed mutations below name the effect and hand over bounded id
# lists, and the funnel owns the DELETE, the interrupt marker, the committed-count resync, and the
# watermark advance — including the IN-placeholder run, which it builds from the validated list's
# LENGTH rather than from its data.
_CONTROL_REVISION_SQL = (
    "SELECT inventory_revision FROM verification_code_inventory_state WHERE state_id=1"
)
_CONTROL_FILE_SHA_SQL = "SELECT file_id,content_sha256 FROM verification_code_files"


def _chunks(values: list[Any], size: int) -> Iterator[list[Any]]:
    for start in range(0, len(values), size):
        yield values[start:start + size]


def _delete_requests(effects: dict[str, Any]) -> Iterable[dict[str, Any]]:
    """The audit's invalidation as bounded typed requests, one transaction each."""
    for chunk in _chunks(list(effects["removed_line_ids"]), _ID_CHUNK):
        yield {"removed_line_ids": chunk}
    for chunk in _chunks(list(effects["invalidated_file_ids"]), _ID_CHUNK):
        yield {"invalidated_file_ids": chunk}
    if effects["interrupt"]:
        yield {"interrupt": True}


def _refresh_profile_counts(effects: dict[str, Any]) -> None:
    """Shard half of the profile-count refresh; control facts arrive precomputed in effects.

    The reads are typed operations (task 6.1): the profile rows carry their own payload count, which
    removes the COUNT round trip this loop used to pay per profile, and the blocked-file set comes
    off the typed file-status page instead of an interpolated ``state IN (...)`` literal.

    The WRITES are one typed ``vector/profile-counts`` transaction since task 6.2. They were the
    last unbatched compound shard write in the repository — statement-by-statement UPDATEs on the
    autocommit ``ShardConn``, so a failure part-way left some profiles restamped and the rest not.
    """
    from .. import vector_store

    checked_at = effects["checked_at"]
    eligible = set(effects["eligible_file_ids"])
    updates: list[dict[str, Any]] = []
    for scope in ("file", "line"):
        for profile in vector_store.profile_read(_CORPUS, scope=scope)["profiles"]:
            profile_key = int(profile["profile_key"])
            state = str(profile["state"])
            # 0 for any storage type without a payload table, exactly as the branch it replaces.
            update: dict[str, Any] = {
                "scope": scope, "profile_key": profile_key,
                "committed_vector_count": int(profile["payload_rows"]),
            }
            if state == "active":
                if scope == "line":
                    update["expected_vector_count"] = int(effects["nonblank_line_count"])
                else:
                    blocked = {
                        int(row["file_id"])
                        for page in vector_store.iter_file_status_pages(
                            _CORPUS, profile_key=profile_key, states=_BLOCKED_STATE_NAMES,
                            page_size=_STATUS_PAGE_ROWS)
                        for row in page
                    }
                    update["expected_vector_count"] = len(eligible - blocked)
            updates.append(update)
    for batch in _chunks(updates, _STATEMENT_BATCH):
        vector_store.profile_counts(_CORPUS, checked_at=checked_at, updates=batch)


def apply_shard_maintenance(effects: dict[str, Any]) -> str | None:
    """Apply collected effects through the funnel; returns a warning string on degrade, else None."""
    from .. import vector_store
    from ..vector_registry import corpus_row, shard_file

    try:
        if not shard_file(corpus_row(_CORPUS)).is_file():
            return None
    except KaizenDenied as denied:
        return f"{denied.code}: corpus registry unavailable, shard maintenance deferred"
    try:
        for request in _delete_requests(effects):
            vector_store.maintenance_apply(
                _CORPUS, checked_at=effects["checked_at"], **request)
        _refresh_profile_counts(effects)
    except KaizenDenied as denied:
        detail = str(denied.fields.get("error") or "shard vector maintenance deferred to the next audit")
        return f"{denied.code}: {detail[:300]}"
    return None


# --- reconcile_derived: the convergence AUTHORITY (D-01, plan task 5.4) -------------------------


class _Batches:
    """Bounded ``vector/converge`` batches; each flush is one BEGIN IMMEDIATE...COMMIT and one frame.

    The plan asks for "one funnel transaction", and at corpus scale that cannot hold: the REQUEST
    frame is capped exactly as the response is — ``send_request`` returns the PAYLOAD_TOO_LARGE
    refusal when the encoded request exceeds ``MAX_LINE_BYTES`` — so a full sweep's delete set fits
    neither one frame nor, therefore, one transaction. The bounded resolution keeps every property
    that mattered: each batch is atomic, every delete is idempotent, and the watermark advances only
    in the final batch, so a crash between batches costs a re-sweep and never a lost invalidation or
    a duplicated effect. A sweep whose deletes fit one batch — every steady-state sweep — is
    literally one transaction.
    """

    def __init__(self, checked_at: str) -> None:
        self.checked_at = checked_at
        self.pending: list[dict[str, Any]] = []
        self.deletes = 0
        self.batches = 0

    def delete(self, entry: dict[str, Any]) -> None:
        self.pending.append(entry)
        self.deletes += 1
        if len(self.pending) >= _STATEMENT_BATCH:
            self._flush()

    def close(self, **tail: Any) -> None:
        """Carry the interrupt marker, the resync, and the guarded watermark advance in the LAST
        batch, and flush it even when nothing was deleted."""
        self._flush(**tail)

    def _flush(self, **tail: Any) -> None:
        from .. import vector_store

        if not self.pending and not tail:
            return
        vector_store.converge(_CORPUS, checked_at=self.checked_at, deletes=self.pending, **tail)
        self.pending = []
        self.batches += 1


def _payload_delete(kind: str, storage: str, chunk: list[int]) -> dict[str, Any]:
    return {"kind": kind, "storage": storage, "ids": chunk}


def _stray_payload_delete(storage: str, chunk: list[int]) -> dict[str, Any]:
    """Payload rows with no status row, kept per ``(profile_key, file_id)``.

    ``integrity.py`` reports this leg per profile, so a file-id-level repair would leave a violation
    the scanner keeps raising and this sweep can never clear — the authority and the scanner would
    disagree permanently. The funnel's correlated NOT EXISTS keeps the profile dimension inside one
    bounded statement instead of enumerating profiles.
    """
    return {"kind": "stray_file_payload", "storage": storage, "ids": chunk}


def _absent_line_ids(page: list[int]) -> list[int]:
    """The ids in one shard page with no ``verification_code_lines`` row — sound since task 5.1.

    Before the monotonic allocator this test was unsound: a retired id could be reissued to unrelated
    content and a stale vector would silently re-attach to it. The control side is a LOCAL connection
    and crosses no loopback frame, so only the page it is handed needs bounding.
    """
    from ..db import read_retry

    def operation(conn: Any) -> list[int]:
        present: set[int] = set()
        for chunk in _chunks(page, _ID_CHUNK):
            placeholders = ",".join("?" for _ in chunk)
            present.update(int(row[0]) for row in conn.execute(
                f"SELECT line_id FROM verification_code_lines WHERE line_id IN ({placeholders})",
                chunk,
            ).fetchall())
        return [line_id for line_id in page if line_id not in present]

    return read_retry(operation)


def _orphan_line_leg(batches: _Batches) -> int:
    """Shard line ids absent from control, paged by 3.6's enumeration and folded page by page.

    Deleting from the table being paged is safe: the cursor only moves forward and every id deleted
    has already been passed, so no unread row is disturbed. Accumulating the ids instead would keep
    exactly the memory cost the paging exists to remove.
    """
    from .. import vector_store

    found = 0
    for storage, _table in _LINE_PAGE_TABLES:
        for page in vector_store.iter_shard_id_pages(_CORPUS, scope="line", storage=storage):
            orphans = _absent_line_ids(page)
            found += len(orphans)
            for chunk in _chunks(orphans, _ID_CHUNK):
                batches.delete(_payload_delete("line_payload", storage, chunk))
    return found


def _stray_payload_leg(batches: _Batches) -> None:
    """Run BEFORE the file-status leg, so the status rows it reads have not been deleted yet.

    The statement is emitted per page chunk without first asking whether that chunk holds a stray:
    the predicate lives inside the DELETE, so a chunk with nothing to remove costs one bounded no-op
    rather than an extra round trip. ``delete_statements`` therefore counts statements ISSUED, not
    rows removed — which is the number the frequency bound is about.
    """
    from .. import vector_store

    for storage, _table in _FILE_PAGE_TABLES:
        for page in vector_store.iter_shard_id_pages(_CORPUS, scope="file", storage=storage):
            for chunk in _chunks(page, _ID_CHUNK):
                batches.delete(_stray_payload_delete(storage, chunk))


def _file_status_leg(batches: _Batches, control_sha: dict[int, str]) -> int:
    """Status rows whose owner is gone from control or whose recorded source hash has moved.

    Paged on the table's own PRIMARY KEY by ``vector/file-status-page`` (task 6.1), which replaced
    the keyset loop this function used to hand-roll. ``iter_shard_id_pages`` cannot serve it — that
    op maps only the four vector payload tables — and a single-column cursor would drop rows at a
    page boundary whenever one file carries a status row per profile, which is the defect the id
    page's DISTINCT exists to prevent. The invalid set is bounded by the FILE count, not the line
    count, so holding it is the same bound ``control_sha`` already carries.
    """
    from .. import vector_store

    invalid: set[int] = set()
    for page in vector_store.iter_file_status_pages(_CORPUS, page_size=_STATUS_PAGE_ROWS):
        for row in page:
            expected = control_sha.get(int(row["file_id"]))
            if expected is None or str(row["source_sha256"]) != expected:
                invalid.add(int(row["file_id"]))
    for chunk in _chunks(sorted(invalid), _ID_CHUNK):
        for storage, _table in _FILE_PAGE_TABLES:
            batches.delete(_payload_delete("file_payload", storage, chunk))
        batches.delete({"kind": "file_status", "ids": chunk})
    return len(invalid)


def _shard_watermark() -> int:
    """``last_applied_inventory_revision``; 0 when the singleton has somehow not been seeded."""
    from .. import vector_store

    return int(vector_store.build_state(_CORPUS)["applied_revision"] or 0)


def reconcile_derived(*, checked_at: str | None = None) -> dict[str, Any]:
    """Converge the shard onto the control inventory. Idempotent, bounded, and event-free.

    Four legs, all re-derived from durable state: orphan line ids; payload rows with no status row;
    status rows whose owner or source hash disagrees with control; and the build-control interrupt
    marker, whose fact is ``fenced_inventory_revision`` against the control revision (the same leg
    K1 reports). Nothing consults the integrity scan — that returns a violation COUNT and a six-row
    sample, so it cannot enumerate the rows a repair needs.

    The watermark bounds how OFTEN this does work, and equality is the test rather than ``<``. A
    watermark AHEAD of control is the asymmetric-restore window — control restored older than its
    shard — where the shard holds vectors for lines the restored control never had, so it must
    sweep, and it then stamps the watermark DOWN to the revision it actually converged against. The
    stamp is the revision READ AT THE START: if control moves mid-sweep the shard is converged to
    the old revision, not the new one, and claiming otherwise would silence the very lag surface an
    operator watches.

    Never raises on a derived-state fault (ARC-066): the audit-end call site runs after the control
    commit, so a raise would discard a complete record-plane audit over a vector-plane fault. The
    caller owns the funnel lifecycle — both call sites already hold a ``funnel_lifecycle`` block, and
    opening a second one here would retire a funnel the caller is about to reuse.
    """
    from ..db import read_retry
    from ..vector_registry import corpus_row, shard_file

    stamp = checked_at or datetime.now(timezone.utc).isoformat()
    record: dict[str, Any] = {
        "corpus_id": _CORPUS, "state": "skipped", "inventory_revision": None,
        "applied_revision": None, "orphan_line_ids": 0, "invalidated_file_ids": 0,
        "delete_statements": 0, "batches": 0, "watermark_advanced": False, "degraded": None,
    }
    batches = _Batches(stamp)
    try:
        if not shard_file(corpus_row(_CORPUS)).is_file():
            return record
        revision = int(read_retry(
            lambda conn: conn.execute(_CONTROL_REVISION_SQL).fetchone()[0]))
        applied = _shard_watermark()
        record.update({"inventory_revision": revision, "applied_revision": applied})
        if applied == revision:
            record["state"] = "converged"
            return record
        record["state"] = "swept"
        control_sha = read_retry(lambda conn: {
            int(row[0]): str(row[1]) for row in conn.execute(_CONTROL_FILE_SHA_SQL).fetchall()})
        record["orphan_line_ids"] = _orphan_line_leg(batches)
        _stray_payload_leg(batches)
        record["invalidated_file_ids"] = _file_status_leg(batches, control_sha)
        # Deleting payload rows makes ``committed_vector_count`` disagree with the payload it
        # counts, which is the ``committed_count`` leg K1 reports. A sweep that repaired three
        # invariants and raised a fourth would not have converged, so the funnel re-derives the
        # count from the payload — a shard-local fact needing no control read — in the same
        # transaction as the deletes. ``expected_vector_count`` is deliberately NOT touched: that is
        # a control-derived expectation the audit's profile refresh owns.
        batches.close(
            interrupt_revision=revision,
            resync_committed=bool(batches.deletes),
            expect_applied_revision=applied,
            advance_to=revision,
        )
        record["watermark_advanced"] = True
    except KaizenDenied as denied:
        detail = str(denied.fields.get("error") or "shard convergence deferred to the next sweep")
        record.update({"state": "degraded", "degraded": f"{denied.code}: {detail[:300]}"})
    finally:
        record["delete_statements"] = batches.deletes
        record["batches"] = batches.batches
        # In ``finally`` so every leg projects -- swept, converged, skipped and degraded alike. Each
        # of the four is a state a no-start status read must be able to show, and the degraded leg
        # is the one that matters most: it is reached when the shard stopped answering, which is
        # precisely when a reader must not go looking for a funnel to ask. The call itself is
        # best-effort and no-start, so it cannot turn a completed sweep into a failure.
        status_projection.project(_CORPUS, source="maintenance", observed_at=stamp)
    return record
