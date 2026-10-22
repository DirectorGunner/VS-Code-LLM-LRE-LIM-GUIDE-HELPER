"""Typed maintenance requests of the vector store: file status, calibration, profile validation, counts, promotion,
pruning, maintenance apply, chunk registration, convergence, shard pragmas, the shard swap and the shard snapshot.

Every request goes through the vector_store seam (its typed mutation, its confirmed send and its answer check), so
this module opens no shard and spawns nothing beyond what the seam does.
"""

from __future__ import annotations

from typing import Any

from . import vector_store


def file_status_write(corpus_id: str, *, profile_key: int, file_id: int, source_sha256: str,
                      token_count: int, context_limit: int, state: str, reason_code: str | None,
                      checked_at: str) -> None:
    """Record one file's vector eligibility: ineligible, blocked, or failed with its reason."""
    vector_store._typed_mutation(corpus_id, "vector/file-status-write", {
        "profile_key": int(profile_key), "file_id": int(file_id), "source_sha256": source_sha256,
        "token_count": int(token_count), "context_limit": int(context_limit), "state": state,
        "reason_code": reason_code, "checked_at": checked_at,
    })


def calibration_sample(corpus_id: str, *, storage_layout_id: str, vector_count: int,
                       allocated_growth: int, checked_at: str) -> None:
    """Fold one run's observed vector count and page growth into the local calibration row."""
    vector_store._typed_mutation(corpus_id, "vector/calibration-sample", {
        "storage_layout_id": storage_layout_id, "vector_count": int(vector_count),
        "allocated_growth": int(allocated_growth), "checked_at": checked_at,
    })


def profile_validate(corpus_id: str, *, mode: str, revision: int, checked_at: str,
                     scopes: list[dict[str, Any]], lease_expires_at: str | None = None) -> None:
    """Prove BOTH scopes' payload coverage, then stamp validation and move the build control."""
    args: dict[str, Any] = {"mode": mode, "revision": int(revision), "checked_at": checked_at,
                            "scopes": scopes}
    if lease_expires_at is not None:
        args["lease_expires_at"] = lease_expires_at
    vector_store._typed_mutation(corpus_id, "vector/profile-validate", args)


def profile_counts(corpus_id: str, *, checked_at: str, updates: list[dict[str, Any]]) -> int:
    """Restamp profile counts from control-derived expectations, as ONE transaction."""
    response = vector_store._typed_mutation(corpus_id, "vector/profile-counts", {
        "checked_at": checked_at, "updates": updates})
    return int(response.get("updated") or 0)


def promote(corpus_id: str, *, mode: str, checked_at: str, scopes: list[dict[str, Any]],
            expect_control_state: str | None = None, candidate_state: str | None = None,
            previous_state: str | None = None, recovering: bool = False,
            failure_code: str | None = None) -> None:
    """One promotion leg (``activate``, ``restore``, or ``cleanup``) as one transaction."""
    vector_store._typed_mutation(corpus_id, "vector/promote", {
        "mode": mode, "checked_at": checked_at, "scopes": scopes,
        "expect_control_state": expect_control_state, "candidate_state": candidate_state,
        "previous_state": previous_state, "recovering": bool(recovering),
        "failure_code": failure_code,
    })


def profile_prune(corpus_id: str, *, scope: str, profile_key: int,
                  checked_at: str) -> dict[str, Any]:
    """Delete one profile's payload and status rows in one transaction; the profile row stays."""
    response = vector_store._typed_mutation(corpus_id, "vector/profile-prune", {
        "scope": scope, "profile_key": int(profile_key), "checked_at": checked_at,
    })
    return {name: response.get(name) for name in (
        "scope", "profile_key", "profile_id", "state", "payload_rows_removed",
        "status_rows_removed")}


def maintenance_apply(corpus_id: str, *, checked_at: str,
                      invalidated_file_ids: list[int] | None = None,
                      interrupt: bool = False) -> int:
    """One bounded chunk of the audit's opportunistic invalidation, as one transaction.

    The file is the whole request: the audit knows which files changed, and the funnel removes every
    row that hangs off one: the file's vector and status, its chunk rows, and each chunk's vector.
    """
    response = vector_store._typed_mutation(corpus_id, "vector/maintenance-apply", {
        "checked_at": checked_at,
        "invalidated_file_ids": [int(value) for value in (invalidated_file_ids or [])],
        "interrupt": bool(interrupt),
    })
    return int(response.get("statements") or 0)


def chunk_register(corpus_id: str, *, file_id: int, registered_at: str,
                   chunks: list[dict[str, Any]]) -> dict[str, Any]:
    """Make the shard's chunk rows for one file exactly ``chunks``, and return their ids in order.

    ``chunks`` is ``[{"start_line": int, "end_line": int, "chunk_sha256": str}]`` in file order. A
    block whose span and digest both survive keeps its id and its vector; every other row of that
    file leaves with its payload.
    """
    response = vector_store._typed_mutation(corpus_id, "vector/chunk-register", {
        "file_id": int(file_id), "registered_at": registered_at, "chunks": chunks,
    })
    return {
        "chunk_ids": [int(value) for value in (response.get("chunk_ids") or [])],
        "registered": int(response.get("registered") or 0),
        "removed": int(response.get("removed") or 0),
        "retained": int(response.get("retained") or 0),
    }


def converge(corpus_id: str, *, checked_at: str, deletes: list[dict[str, Any]],
             interrupt_revision: int | None = None, resync_committed: bool = False,
             expect_applied_revision: int | None = None,
             advance_to: int | None = None) -> None:
    """One bounded batch of the convergence sweep, optionally carrying its guarded applied revision advance."""
    vector_store._typed_mutation(corpus_id, "vector/converge", {
        "checked_at": checked_at, "deletes": deletes, "interrupt_revision": interrupt_revision,
        "resync_committed": bool(resync_committed),
        "expect_applied_revision": expect_applied_revision, "advance_to": advance_to,
    })


def shard_pragma(corpus_id: str, name: str) -> Any:
    response = vector_store._ok(vector_store.request(corpus_id, "vector/pragma", {"name": name}), corpus_id, "vector/pragma")
    return response.get("value")


def swap_shard(corpus_id: str, replacement_name: str) -> int:
    """Funnel-owned bulk-rebuild cutover: the builder writes its finished replacement
    NEXT TO the shard file and hands the funnel its bare name; the funnel quiesces, closes,
    replaces, and reopens. No caller may ever rename over a shard itself. Returns the new shard
    size in bytes."""
    response = vector_store._typed_mutation(corpus_id, "vector/swap", {"replacement": replacement_name})
    return int(response.get("shard_bytes") or 0)


def snapshot_shard(corpus_id: str, name: str, *, shard_path: Any) -> dict[str, Any]:
    """Ask a LIVE funnel to write a verified standalone copy of its shard beside itself.

    Deliberately not routed through ``request``: the backup must never spawn a daemon, and "no funnel
    answered" is a legitimate outcome that falls through to the caller's lock-held copy rather than
    an error to recover from. ``shard_path`` keeps the request off the control database, which a
    backup may not assume is readable. Returns the funnel's ``{name, bytes, sha256}``.

    The read-parameter schema is stamped here rather than by ``_typed_read`` for that same reason:
    the no-spawn path cannot go through ``request``. It is still this module that decides the
    version, which is the property the no-fallback rule needs.
    """
    from .vector_funnel import READ_SCHEMA_VERSION

    return vector_store._ok(vector_store._send(corpus_id, "vector/snapshot",
                     {"schema": READ_SCHEMA_VERSION, "name": name}, shard_path=shard_path),
               corpus_id, "vector/snapshot")
