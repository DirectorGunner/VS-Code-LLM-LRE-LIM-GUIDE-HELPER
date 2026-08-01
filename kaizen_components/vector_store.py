"""vector_store: the sole client seam to vector data (ARC-054) — confirm/trigger + typed ops.

Every vector read or write in the engine routes through here. The seam confirms a live funnel for
the corpus (pidfile + ping), spawns one on demand when absent (ARC-055), and speaks the funnel's
loopback ops. No module other than vector_funnel may open a shard file; this module never opens
one itself.
"""

from __future__ import annotations

import contextlib
import json
import os
import secrets
import subprocess
import sys
import time
from contextvars import ContextVar
from pathlib import Path as pathlib_Path
from typing import Any, Iterator

from .denials import KaizenDenied
from .code_vectors.shard_schema import encode_blob

_SPAWN_WAIT_SECONDS = 8.0
_REQUEST_TIMEOUT = 30.0
# Past the funnel's own 1.0 s stop tick (``vector_funnel.run_funnel``) plus its bounded cleanup and
# interpreter teardown. The verification must WAIT for the exit, never sample once for it.
_FUNNEL_EXIT_WAIT_SECONDS = 15.0

# Start ids minted inside the innermost ``funnel_lifecycle`` block, or None when no block is open. A
# context variable rather than a module global so a nested or concurrent scan sees only its own
# starts; a thread that starts a funnel without entering the block records nothing, which fails in
# the safe direction (an unclaimed funnel is left running).
_SPAWN_LEDGER: ContextVar[list[str] | None] = ContextVar("kaizen_funnel_spawn_ledger", default=None)


def _send(corpus_id: str, op: str, args: dict[str, Any], *, timeout: float = _REQUEST_TIMEOUT,
          shard_path: Any = None) -> dict[str, Any]:
    """One loopback request to the corpus funnel; ConnectionError when no funnel is listening.

    ``shard_path`` supplies the synthetic transport root directly instead of resolving it through
    ``corpus_row``. K3 needs that: ``corpus_row`` reads the control database through ``fetch_one``,
    whose first statement is ``ensure_schema()``, and a backup has to work on precisely the
    databases that write gate refuses.

    The envelope carries this engine's ``FUNNEL_PROTOCOL``, stamped HERE and nowhere else: ARC-064
    requires a versioned contract and the P-01 ruling forbids a compatibility fallback, so exactly
    one place decides what version a request claims and a funnel from a different era refuses it
    rather than guessing (``vector_funnel.FunnelService._protocol_denial``).
    """
    from .orchestration.loopback import send_request
    from .vector_funnel import FUNNEL_PROTOCOL
    from .vector_registry import corpus_row, funnel_runtime_dir, shard_file

    root = pathlib_Path(shard_path) if shard_path is not None else shard_file(corpus_row(corpus_id))
    runtime_dir = funnel_runtime_dir(corpus_id)
    token_file = runtime_dir / "funnel.token"
    if not token_file.is_file():
        raise ConnectionError("no funnel token present")
    token = token_file.read_text(encoding="utf-8").strip()
    return send_request(
        root, runtime_dir,
        {"op": op, "token": token, "args": args, "epoch": 0, "protocol": FUNNEL_PROTOCOL},
        timeout=timeout,
    )


def _spawn_funnel(corpus_id: str) -> str:
    """Detached, windowless spawn of the corpus funnel daemon; returns the start id it was given.

    cwd is the ENGINE root (the package's parent), never the data-plane REPO_ROOT: an isolated
    KAIZEN_REPO_ROOT plane holds only AI/, and ``-m kaizen_components...`` must resolve from the
    engine tree while paths keep following the inherited KAIZEN_REPO_ROOT environment.

    The env is composed, never inherited: the daemon that spawns a funnel may hold the selected
    provider's credential, and the funnel needs none of it (it stores caller-supplied vectors and
    never calls an embedding backend).

    Each start carries a fresh label that the daemon republishes in its identity file, which is how a
    caller later recognises the funnel it started (``funnel_lifecycle``). The label, not the pid:
    ``Popen.pid`` names the process we launched, and on Windows a venv ``python.exe`` is a launcher
    stub that runs the real interpreter as a further process, so the pid holding the shard is not the
    one we saw. The label is minted AND recorded here because this is the single place a funnel comes
    into existence — an ownership claim built at a call site could be bypassed by a future caller."""
    import kaizen_components

    from .orchestration.children import compose_child_env

    engine_root = str(pathlib_Path(kaizen_components.__file__).resolve().parents[1])
    kwargs: dict[str, Any] = {
        "cwd": engine_root,
        "env": compose_child_env(),
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
    }
    if os.name == "nt":
        # CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP: ARC-055 funnels are background utility
        # daemons — no console window may appear. CREATE_NO_WINDOW must NOT be combined with
        # DETACHED_PROCESS (the flags are mutually exclusive; the combination let Windows Terminal
        # pop a visible empty window per funnel).
        kwargs["creationflags"] = 0x08000000 | 0x00000200
    else:
        kwargs["start_new_session"] = True
    start_id = secrets.token_hex(8)
    subprocess.Popen(
        [sys.executable, "-m", "kaizen_components.vector_funnel", "--corpus", corpus_id,
         "--start-id", start_id],
        **kwargs,
    )
    ledger = _SPAWN_LEDGER.get()
    if ledger is not None:
        ledger.append(start_id)
    return start_id


def request(corpus_id: str, op: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
    """Confirm/trigger request: reach the live funnel, else spawn it and retry within a bound."""
    payload = args or {}
    try:
        return _send(corpus_id, op, payload)
    except (ConnectionError, OSError):
        pass
    _spawn_funnel(corpus_id)
    deadline = time.monotonic() + _SPAWN_WAIT_SECONDS
    last_error: Exception | None = None
    while time.monotonic() < deadline:
        time.sleep(0.15)
        try:
            return _send(corpus_id, op, payload)
        except (ConnectionError, OSError) as error:
            last_error = error
    raise KaizenDenied(
        "DENIED_VECTOR_FUNNEL_UNAVAILABLE",
        {"corpus_id": corpus_id, "op": op,
         "required_action": "the corpus funnel did not come up; check AI/work/orchestration/vector/<corpus>/"},
        exit_code=1,
    ) from last_error


def _ok(response: dict[str, Any], corpus_id: str, op: str) -> dict[str, Any]:
    if response.get("status") != "OK":
        raise KaizenDenied(
            str(response.get("code") or "DENIED_VECTOR_OP_FAILED"),
            {"corpus_id": corpus_id, "op": op,
             **{k: v for k, v in response.items() if k not in ("status", "code")}},
            exit_code=2,
        )
    return response


# --- typed surface (the nine caller families use exactly these) ---------------------------------

def search(corpus_id: str, *, vector: bytes, limit: int = 20, **filters: Any) -> list[dict[str, Any]]:
    """Rank by cosine distance inside the funnel; returns [{id|chunk_id, distance}]."""
    response = _ok(request(corpus_id, "vector/search",
                           {"vector_b64": encode_blob(vector), "limit": limit, **filters}), corpus_id, "vector/search")
    return list(response.get("results") or [])


def upsert(corpus_id: str, rows: list[dict[str, Any]], *, mode: str = "replace", **scope: Any) -> int:
    """Serialized in-place incremental writes through the funnel (ARC-054 owner ruling)."""
    response = _ok(request(corpus_id, "vector/upsert", {"rows": rows, "mode": mode, **scope}), corpus_id, "vector/upsert")
    return int(response.get("rows") or 0)


def status(corpus_id: str) -> dict[str, Any]:
    return _ok(request(corpus_id, "vector/status", {}), corpus_id, "vector/status")


def purge_test(corpus_id: str) -> int:
    response = _ok(request(corpus_id, "vector/purge-test", {}), corpus_id, "vector/purge-test")
    return int(response.get("deleted") or 0)


def iter_shard_id_pages(corpus_id: str, *, scope: str, storage: str = "float32",
                        profile_key: int | None = None,
                        page_size: int | None = None) -> Iterator[list[int]]:
    """Yield keyset-ordered pages of DISTINCT owner ids from a vector payload table.

    One unbounded ``SELECT line_id FROM ...`` stops working once a build covers the corpus: the
    response outgrows ``MAX_LINE_BYTES`` and the transport REPLACES the frame with
    PAYLOAD_TOO_LARGE, so the caller is denied outright rather than short-read. This pages instead,
    and yields each page rather than a finished set so the caller can fold it away — a count, a
    diff — because fixing the frame while still accumulating every id in memory would be no fix.

    Termination is an EMPTY page, not a short one: the funnel clamps the page size to its own
    frame-derived cap (``vector_funnel.ID_PAGE_ROWS``), so a client cannot read the end of the
    table out of a page length it did not choose. ``page_size`` is a further bound for a caller
    that wants smaller pages; it can never raise the cap.
    """
    after: int | None = None
    while True:
        args: dict[str, Any] = {"scope": scope, "storage": storage}
        if after is not None:
            args["after"] = after
        if profile_key is not None:
            args["profile_key"] = profile_key
        if page_size is not None:
            args["limit"] = page_size
        response = _ok(request(corpus_id, "vector/id-page", args), corpus_id, "vector/id-page")
        ids = [int(value) for value in (response.get("ids") or [])]
        if not ids:
            return
        yield ids
        after = ids[-1]


# --- typed read surface (ARC-064) ---------------------------------------------------------------
#
# Each wrapper below names a FACT and gets back named columns. No caller assembles SQL, names a
# table, or supplies a filter clause; the funnel owns every identifier and every bound. The paging
# wrappers yield a page at a time rather than a finished list for the reason ``iter_shard_id_pages``
# states — a caller that must fold a corpus-scale answer away cannot be handed all of it.


def _typed_read(corpus_id: str, op: str, args: dict[str, Any]) -> dict[str, Any]:
    """One typed funnel read, stamped with this engine's read-parameter schema version.

    The version is stamped HERE rather than at each call site: ARC-064 requires a versioned
    parameter schema and the P-01 ruling forbids a compatibility fallback, so exactly one place may
    decide what version a request claims, and a client that has not been rebuilt is denied rather
    than served.
    """
    from .vector_funnel import READ_SCHEMA_VERSION

    return _ok(request(corpus_id, op, {"schema": READ_SCHEMA_VERSION, **args}), corpus_id, op)


def _named(columns: list[str], row: list[Any]) -> dict[str, Any]:
    """Pair a typed read's column names with one row, decoding any tagged blob."""
    return {name: decode_read_blob(value) for name, value in zip(columns, row)}


def status_projection(corpus_id: str, *, limit: int = 16) -> dict[str, Any]:
    """Bell warnings, the build row, and the maintenance watermark from ONE funnel request.

    ARC-063 bars a status read from prolonging a funnel, so the count of round trips is part of the
    contract rather than an implementation detail: one request, three facts.
    """
    response = _typed_read(corpus_id, "vector/status-projection", {"limit": int(limit)})
    build = response.get("build")
    return {
        "warning_columns": list(response.get("warning_columns") or []),
        "build_columns": list(response.get("build_columns") or []),
        "warnings": [list(row) for row in (response.get("warnings") or [])],
        "build": None if build is None else list(build),
        "applied_revision": response.get("applied_revision"),
    }


def build_state(corpus_id: str, *, storage_layout_id: str | None = None) -> dict[str, Any]:
    """The build-control singleton, the maintenance watermark, and one storage-calibration row."""
    args: dict[str, Any] = {}
    if storage_layout_id is not None:
        args["storage_layout_id"] = str(storage_layout_id)
    response = _typed_read(corpus_id, "vector/build-state", args)
    control, calibration = response.get("control"), response.get("calibration")
    return {
        "control": None if control is None else _named(response["control_columns"], control),
        "calibration": (None if calibration is None
                        else _named(response["calibration_columns"], calibration)),
        "applied_revision": response.get("applied_revision"),
    }


def profile_read(corpus_id: str, *, scope: str, profile_key: int | None = None,
                 profile_id: str | None = None, state: str | None = None,
                 limit: int | None = None) -> dict[str, Any]:
    """One scope's profile rows with their payload counts, plus the next free ``profile_key``.

    Returns ``{"profiles": [{column: value, ..., "payload_rows": n}], "next_profile_key": n}``. The
    payload count arrives on the row rather than from a second read, which is what removes the
    per-profile round trip the migrated call sites used to pay inside their loops.
    """
    args: dict[str, Any] = {"scope": scope}
    if profile_key is not None:
        args["profile_key"] = int(profile_key)
    if profile_id is not None:
        args["profile_id"] = str(profile_id)
    if state is not None:
        args["state"] = str(state)
    if limit is not None:
        args["limit"] = int(limit)
    response = _typed_read(corpus_id, "vector/profile-read", args)
    columns = list(response.get("columns") or [])
    return {
        "profiles": [_named(columns, row) for row in (response.get("profiles") or [])],
        "next_profile_key": int(response.get("next_profile_key") or 1),
    }


def iter_file_status_pages(corpus_id: str, *, profile_key: int | None = None,
                           states: tuple[str, ...] | None = None,
                           page_size: int | None = None) -> Iterator[list[dict[str, Any]]]:
    """Yield keyset-ordered pages of ``code_vector_file_status`` rows.

    The cursor is the table's whole PRIMARY KEY. A single-column cursor would drop rows at a page
    boundary whenever one file carries a status row per profile, which is the same defect the id
    page's DISTINCT exists to prevent. Termination is an EMPTY page, never a short one.
    """
    after: list[Any] | None = None
    while True:
        args: dict[str, Any] = {}
        if profile_key is not None:
            args["profile_key"] = int(profile_key)
        if states is not None:
            args["states"] = list(states)
        if page_size is not None:
            args["limit"] = int(page_size)
        if after is not None:
            args["after"] = after
        response = _typed_read(corpus_id, "vector/file-status-page", args)
        rows = list(response.get("rows") or [])
        if not rows:
            return
        columns = list(response.get("columns") or [])
        yield [_named(columns, row) for row in rows]
        after = [rows[-1][0], rows[-1][1]]


def iter_integrity_facts(corpus_id: str, *, fact: str, scope: str | None = None,
                         storage: str | None = None,
                         page_size: int | None = None) -> Iterator[list[dict[str, Any]]]:
    """Yield keyset-ordered pages of one named K1 vector-plane fact.

    The legs this replaces materialised every violating row into a single response. At corpus scale
    the transport REFUSES that frame rather than truncating it, so the scan failed outright; folding
    each page to a count and a six-row sample is what keeps K1 working on a covered repository.
    """
    after: list[Any] | None = None
    while True:
        args: dict[str, Any] = {"fact": fact}
        if scope is not None:
            args["scope"] = scope
        if storage is not None:
            args["storage"] = storage
        if page_size is not None:
            args["limit"] = int(page_size)
        if after is not None:
            args["after"] = after
        response = _typed_read(corpus_id, "vector/integrity-facts", args)
        rows = list(response.get("rows") or [])
        if not rows:
            return
        columns = list(response.get("columns") or [])
        yield [_named(columns, row) for row in rows]
        after = [rows[-1][0]] if fact == "capacity_projection" else [rows[-1][0], rows[-1][1]]


def self_smoke(corpus_id: str, *, scope: str, profile_key: int,
               storage: str = "float32") -> dict[str, Any]:
    """One native cosine self-distance sample from a profile's payload.

    Returns ``{"owner_id": id|None, "self_distance": float|None}``. ``None`` means the op sampled no
    row. That is an abstention only where the profile genuinely holds no payload; where the caller
    knows payload exists, it is a gate that has stopped answering and must be read as a FAILURE —
    reading the two the same way is what lets a blinded op disable a smoke test in silence.
    """
    return _typed_read(corpus_id, "vector/self-smoke", {
        "scope": scope, "storage": storage, "profile_key": int(profile_key)})


def iter_evidence_chunk_pages(corpus_id: str, *, embedding_model: str | None = None,
                              include_embedding: bool = False,
                              page_size: int | None = None) -> Iterator[list[dict[str, Any]]]:
    """Yield keyset-ordered pages of ``chunk_embeddings``, optionally for one embedding model.

    Without a model the cursor is ``(embedding_model, chunk_id)``, so an unfiltered walk crosses
    every model exactly once instead of stopping at the first boundary — which is what the single
    capped read it replaces did silently, leaving later models invisible.
    """
    after: list[Any] | None = None
    while True:
        args: dict[str, Any] = {"include_embedding": bool(include_embedding)}
        if embedding_model is not None:
            args["embedding_model"] = str(embedding_model)
        if page_size is not None:
            args["limit"] = int(page_size)
        if after is not None:
            args["after"] = after
        response = _typed_read(corpus_id, "vector/evidence-chunk-page", args)
        rows = list(response.get("chunks") or [])
        if not rows:
            return
        columns = list(response.get("columns") or [])
        yield [_named(columns, row) for row in rows]
        after = [rows[-1][0]] if embedding_model is not None else [rows[-1][1], rows[-1][0]]


def evidence_chunks(corpus_id: str, chunk_ids: Any, *,
                    include_embedding: bool = False) -> list[dict[str, Any]]:
    """Every indexed row for a set of chunk ids, batched to the funnel's request bound.

    ARC-064 bounds the request as well as the response, so a caller's id set is split here rather
    than encoded into one frame the transport would replace with PAYLOAD_TOO_LARGE.
    """
    from .vector_funnel import CHUNK_ID_REQUEST_ROWS

    unique = list(dict.fromkeys(str(value) for value in chunk_ids))
    found: list[dict[str, Any]] = []
    for start in range(0, len(unique), CHUNK_ID_REQUEST_ROWS):
        response = _typed_read(corpus_id, "vector/evidence-chunk-read", {
            "chunk_ids": unique[start:start + CHUNK_ID_REQUEST_ROWS],
            "include_embedding": bool(include_embedding),
        })
        columns = list(response.get("columns") or [])
        found.extend(_named(columns, row) for row in (response.get("chunks") or []))
    return found


# --- typed mutation surface (ARC-064) -----------------------------------------------------------
#
# The write half of the typed seam. No caller assembles SQL, names a table, or supplies a filter
# clause; a PRECONDITION is a typed field too, and the funnel tests it inside the same transaction
# that carries the writes it authorizes. Every wrapper below returns after commit or rollback, never
# in between.


def _typed_mutation(corpus_id: str, op: str, args: dict[str, Any]) -> dict[str, Any]:
    """One typed funnel mutation, stamped with this engine's mutation-parameter schema version.

    Stamped HERE rather than at each call site, for the reason ``_typed_read`` states: ARC-064
    requires a versioned parameter schema and the P-01 ruling forbids a compatibility fallback, so
    exactly one place decides what version a request claims and an unrebuilt client is denied.
    """
    from .vector_funnel import MUTATION_SCHEMA_VERSION

    return _ok(request(corpus_id, op, {"schema": MUTATION_SCHEMA_VERSION, **args}), corpus_id, op)


def build_commit(corpus_id: str, *, scope: str, profile_key: int, revision: int, lease_token: str,
                 checked_at: str, lease_expires_at: str, rows: list[dict[str, Any]],
                 file_status: dict[str, Any] | None = None) -> int:
    """Commit fenced vectors: the build fence is a typed field tested inside the transaction.

    ``rows`` is ``[{"id": int, "vector": [float, ...]}]``. ``file_status`` accompanies a single
    file-scope row and marks it ready in the same transaction. Returns the rows committed.
    """
    args: dict[str, Any] = {
        "scope": scope, "profile_key": int(profile_key), "revision": int(revision),
        "lease_token": lease_token, "checked_at": checked_at,
        "lease_expires_at": lease_expires_at, "rows": rows,
    }
    if file_status is not None:
        args["file_status"] = file_status
    response = _typed_mutation(corpus_id, "vector/build-commit", args)
    return int(response.get("committed") or 0)


def build_rollback(corpus_id: str, *, scope: str, profile_key: int, ids: list[int],
                   checked_at: str, error_code: str, drop_file_status: bool = False) -> int:
    """Undo a fenced commit whose inventory moved, and interrupt the build, as one transaction."""
    response = _typed_mutation(corpus_id, "vector/build-rollback", {
        "scope": scope, "profile_key": int(profile_key), "ids": [int(value) for value in ids],
        "checked_at": checked_at, "error_code": error_code,
        "drop_file_status": bool(drop_file_status),
    })
    return int(response.get("removed") or 0)


def build_prepare(corpus_id: str, *, checked_at: str, inventory_revision: int, lease_token: str,
                  lease_expires_at: str, expect_control_state: str | None,
                  profiles: list[dict[str, Any]], calibration: dict[str, Any],
                  projection: dict[str, Any]) -> None:
    """Claim the build: profiles, calibration, capacity projection, expectations, and the lease."""
    _typed_mutation(corpus_id, "vector/build-prepare", {
        "checked_at": checked_at, "inventory_revision": int(inventory_revision),
        "lease_token": lease_token, "lease_expires_at": lease_expires_at,
        "expect_control_state": expect_control_state, "profiles": profiles,
        "calibration": calibration, "projection": projection,
    })


def build_transition(corpus_id: str, *, to: str, checked_at: str, error_code: str | None = None,
                     fail_candidate_profiles: bool = False) -> int:
    """Move the build-control singleton to ``interrupted``, ``failed``, or ``cleaning``."""
    response = _typed_mutation(corpus_id, "vector/build-transition", {
        "to": to, "checked_at": checked_at, "error_code": error_code,
        "fail_candidate_profiles": bool(fail_candidate_profiles),
    })
    return int(response.get("rows") or 0)


def build_expectations(corpus_id: str, *, file_profile_key: int, line_profile_key: int,
                       line_expected_vector_count: int, checked_at: str) -> None:
    """Restamp both profiles' whole-corpus expectations after an unbounded generation pass."""
    _typed_mutation(corpus_id, "vector/build-expectations", {
        "file_profile_key": int(file_profile_key), "line_profile_key": int(line_profile_key),
        "line_expected_vector_count": int(line_expected_vector_count), "checked_at": checked_at,
    })


def file_status_write(corpus_id: str, *, profile_key: int, file_id: int, source_sha256: str,
                      token_count: int, context_limit: int, state: str, reason_code: str | None,
                      checked_at: str) -> None:
    """Record one file's vector eligibility: ineligible, blocked, or failed with its reason."""
    _typed_mutation(corpus_id, "vector/file-status-write", {
        "profile_key": int(profile_key), "file_id": int(file_id), "source_sha256": source_sha256,
        "token_count": int(token_count), "context_limit": int(context_limit), "state": state,
        "reason_code": reason_code, "checked_at": checked_at,
    })


def calibration_sample(corpus_id: str, *, storage_layout_id: str, vector_count: int,
                       allocated_growth: int, checked_at: str) -> None:
    """Fold one run's observed vector count and page growth into the local calibration row."""
    _typed_mutation(corpus_id, "vector/calibration-sample", {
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
    _typed_mutation(corpus_id, "vector/profile-validate", args)


def profile_counts(corpus_id: str, *, checked_at: str, updates: list[dict[str, Any]]) -> int:
    """Restamp profile counts from control-derived expectations, as ONE transaction."""
    response = _typed_mutation(corpus_id, "vector/profile-counts", {
        "checked_at": checked_at, "updates": updates})
    return int(response.get("updated") or 0)


def promote(corpus_id: str, *, mode: str, checked_at: str, scopes: list[dict[str, Any]],
            expect_control_state: str | None = None, candidate_state: str | None = None,
            previous_state: str | None = None, recovering: bool = False,
            failure_code: str | None = None) -> None:
    """One promotion leg — ``activate``, ``restore``, or ``cleanup`` — as one transaction."""
    _typed_mutation(corpus_id, "vector/promote", {
        "mode": mode, "checked_at": checked_at, "scopes": scopes,
        "expect_control_state": expect_control_state, "candidate_state": candidate_state,
        "previous_state": previous_state, "recovering": bool(recovering),
        "failure_code": failure_code,
    })


def maintenance_apply(corpus_id: str, *, checked_at: str, removed_line_ids: list[int] | None = None,
                      invalidated_file_ids: list[int] | None = None,
                      interrupt: bool = False) -> int:
    """One bounded chunk of the audit's opportunistic invalidation, as one transaction."""
    response = _typed_mutation(corpus_id, "vector/maintenance-apply", {
        "checked_at": checked_at,
        "removed_line_ids": [int(value) for value in (removed_line_ids or [])],
        "invalidated_file_ids": [int(value) for value in (invalidated_file_ids or [])],
        "interrupt": bool(interrupt),
    })
    return int(response.get("statements") or 0)


def converge(corpus_id: str, *, checked_at: str, deletes: list[dict[str, Any]],
             interrupt_revision: int | None = None, resync_committed: bool = False,
             expect_applied_revision: int | None = None,
             advance_to: int | None = None) -> None:
    """One bounded batch of the convergence sweep, optionally carrying its guarded watermark."""
    _typed_mutation(corpus_id, "vector/converge", {
        "checked_at": checked_at, "deletes": deletes, "interrupt_revision": interrupt_revision,
        "resync_committed": bool(resync_committed),
        "expect_applied_revision": expect_applied_revision, "advance_to": advance_to,
    })


def evidence_prune(corpus_id: str, *, embedding_models: list[str] | None = None,
                   chunk_ids: list[str] | None = None) -> int:
    """Drop evidence index rows for whole embedding models, or for a bounded chunk-id set."""
    from .vector_funnel import EVIDENCE_NAME_LIMIT

    if (embedding_models is None) == (chunk_ids is None):
        raise KaizenDenied(
            "DENIED_VECTOR_MUTATION_FIELD",
            {"field": "embedding_models",
             "expected": "exactly one of embedding_models or chunk_ids",
             "required_action": "prune by model or by chunk id, never both in one request"},
            exit_code=2,
        )
    names = [str(value) for value in (embedding_models if chunk_ids is None else chunk_ids)]
    key = "embedding_models" if chunk_ids is None else "chunk_ids"
    removed = 0
    for start in range(0, len(names), EVIDENCE_NAME_LIMIT):
        response = _typed_mutation(corpus_id, "vector/evidence-prune",
                                   {key: names[start:start + EVIDENCE_NAME_LIMIT]})
        removed += int(response.get("deleted") or 0)
    return removed


def shard_pragma(corpus_id: str, name: str) -> Any:
    response = _ok(request(corpus_id, "vector/pragma", {"name": name}), corpus_id, "vector/pragma")
    return response.get("value")


def swap_shard(corpus_id: str, replacement_name: str) -> int:
    """Funnel-owned bulk-rebuild cutover (ARC-054): the builder writes its finished replacement
    NEXT TO the shard file and hands the funnel its bare name; the funnel quiesces, closes,
    replaces, and reopens. No caller may ever rename over a shard itself. Returns the new shard
    size in bytes."""
    response = _typed_mutation(corpus_id, "vector/swap", {"replacement": replacement_name})
    return int(response.get("shard_bytes") or 0)


def snapshot_shard(corpus_id: str, name: str, *, shard_path: Any) -> dict[str, Any]:
    """Ask a LIVE funnel to write a verified standalone copy of its shard beside itself.

    Deliberately not routed through ``request``: K3 must never spawn a daemon, and "no funnel
    answered" is a legitimate outcome that falls through to the caller's lock-held copy rather than
    an error to recover from. ``shard_path`` keeps the request off the control database, which a
    backup may not assume is readable. Returns the funnel's ``{name, bytes, sha256}``.

    The read-parameter schema is stamped here rather than by ``_typed_read`` for that same reason —
    the no-spawn path cannot go through ``request``. It is still this module that decides the
    version, which is the property P-01 asks for.
    """
    from .vector_funnel import READ_SCHEMA_VERSION

    return _ok(_send(corpus_id, "vector/snapshot",
                     {"schema": READ_SCHEMA_VERSION, "name": name}, shard_path=shard_path),
               corpus_id, "vector/snapshot")


def funnel_is_live(corpus_id: str) -> bool:
    """True iff the corpus's published funnel currently answers for it (no spawn side effect).

    A bare ``OK`` proves only that something answered on that endpoint, so the verdict is taken
    from identity agreement between the published identity file and the ``ping`` reply. Two
    deliberate fallbacks keep the predicate fail-safe for a caller that would act destructively on
    False: a funnel that does not speak this protocol version, and an answer with no published
    identity to compare it against, both count as live. Only a same-protocol funnel that contradicts
    the corpus's own published identity is refused — under the lifetime lock that state means the
    identity file does not describe the process holding the shard, so the published owner is
    genuinely not live.

    No caller may treat this as permission to touch a shard. K3 used to, and the gap between the
    verdict and its ``copy2`` was a TOCTOU a starting funnel could walk through; it now decides on
    the funnel's own lifetime lock instead (``database_lifecycle/backup_snapshot.snapshot_shards``).
    This predicate reports; it does not exclude.
    """
    from .vector_funnel import FUNNEL_PROTOCOL, TOKEN_NAME, identity_agrees, read_identity
    from .vector_registry import funnel_runtime_dir

    runtime_dir = funnel_runtime_dir(corpus_id)
    try:
        response = _send(corpus_id, "ping", {}, timeout=2.0)
    except (ConnectionError, OSError, KaizenDenied):
        return False
    if response.get("status") != "OK":
        return False
    identity = read_identity(runtime_dir)
    if identity is None or response.get("protocol") != FUNNEL_PROTOCOL:
        return True
    try:
        token = (runtime_dir / TOKEN_NAME).read_text(encoding="utf-8").strip()
    except OSError:
        token = None
    return identity_agrees(identity, response, corpus_id, token=token)


def _request_shutdown(corpus_id: str, nonce: str | None) -> dict[str, Any]:
    """One shutdown request; an unreachable funnel becomes a coded answer rather than an exception."""
    args = {"nonce": nonce} if nonce is not None else {}
    try:
        return _send(corpus_id, "shutdown", args, timeout=5.0)
    except (ConnectionError, OSError) as error:
        return {"status": "ERROR", "code": "VECTOR_FUNNEL_NOT_LISTENING", "error": str(error)[:200]}


def shutdown(corpus_id: str, *, nonce: str | None = None) -> bool:
    """Ask a live funnel to stop (idle cleanup path also exists); False when none is listening.

    ``nonce`` names the exact funnel RUN to stop. Every funnel mints one per run and publishes it in
    its identity file (``vector_funnel.FunnelService.nonce``), and the funnel refuses a shutdown that
    names a different one, so a request that arrives after its intended target already exited kills
    the successor's predecessor rather than the successor. Without a nonce this stays the operator's
    "stop whatever holds this corpus", which is what ``code_vectors/legacy_reset`` means by it.
    """
    return _request_shutdown(corpus_id, nonce).get("status") == "OK"


def _registry_funnel_cleared(corpus_id: str) -> bool | None:
    """Whether ``vector_corpora.funnel_pid`` is clear; None when the registry could not be read.

    Reported, never asserted: ``run_funnel``'s cleanup runs ``record_funnel(corpus_id, None, None)``
    inside a ``try/except`` it is allowed to lose, precisely so a busy control database cannot keep a
    funnel alive. The cleanup a stopped funnel does guarantee is the process, the identity file, and
    the token, all released under the lifetime lock.
    """
    from .vector_registry import corpus_row

    try:
        return corpus_row(corpus_id).get("funnel_pid") is None
    except Exception:  # noqa: BLE001 -- an unreadable registry is "unknown", not a cleanup failure
        return None


def _retire_owned_funnel(corpus_id: str, starts: list[str]) -> dict[str, Any]:
    """Stop the funnel THIS block started, if it is still the one serving, and prove it went away.

    Ownership is the start label the funnel republishes, not "nothing was live before and something
    is live now". A before/after liveness probe cannot tell our funnel from one a concurrent operator
    started in the same window, and it is wrong in the case that matters most: when two starts race,
    the loser exits on the lifetime lock (``vector_funnel.run_funnel``) while its ``_send`` succeeds
    against the winner. The winner publishes its OWN label, so that case resolves correctly here --
    the incumbent is somebody else's and we leave it alone.
    """
    from .orchestration.children import pid_alive
    from .vector_funnel import PIDFILE_NAME, TOKEN_NAME, read_identity
    from .vector_registry import funnel_runtime_dir

    record: dict[str, Any] = {"corpus_id": corpus_id, "starts": list(starts),
                              "started": False, "shutdown": "none"}
    if not starts:
        return record
    runtime_dir = funnel_runtime_dir(corpus_id)
    identity = read_identity(runtime_dir) or {}
    incumbent = identity.get("start_id")
    if not incumbent or str(incumbent) not in starts:
        record.update({"shutdown": "not_owned", "incumbent_start_id": incumbent,
                       "incumbent_pid": identity.get("pid")})
        return record

    try:
        pid = int(identity.get("pid"))
    except (TypeError, ValueError):
        pid = None  # an identity with no usable pid leaves the exit unverifiable, never "verified"
    nonce = str(identity.get("nonce") or "")
    record.update({"started": True, "pid": pid, "nonce": nonce})
    response = _request_shutdown(corpus_id, nonce)
    if response.get("status") == "OK":
        record["shutdown"] = "authenticated"
    elif response.get("code") == "VECTOR_FUNNEL_NOT_LISTENING":
        # Nothing answered: the funnel is already on its way out (idle timeout, orphan guard). Still
        # verify, because "nobody answered" is not yet "the process is gone and its files are cleaned".
        record["shutdown"] = "absent"
    else:
        # It refused our nonce: a successor holds the corpus now and this scan does not own it.
        record.update({"shutdown": "refused", "code": response.get("code")})
        return record

    identity_file = runtime_dir / PIDFILE_NAME
    token_file = runtime_dir / TOKEN_NAME
    deadline = time.monotonic() + _FUNNEL_EXIT_WAIT_SECONDS
    while True:
        gone = (pid is None or not pid_alive(pid)) and not identity_file.exists() and not token_file.exists()
        if gone or time.monotonic() >= deadline:
            break
        time.sleep(0.2)
    exited = None if pid is None else not pid_alive(pid)
    record["exited"] = exited
    record["cleaned"] = {
        "identity_file": not identity_file.exists(),
        "token_file": not token_file.exists(),
        "registry_row": _registry_funnel_cleared(corpus_id),
    }
    record["verified"] = bool(
        exited and record["cleaned"]["identity_file"] and record["cleaned"]["token_file"]
    )
    return record


@contextlib.contextmanager
def funnel_lifecycle(corpus_id: str) -> Iterator[dict[str, Any]]:
    """Own the funnels started inside this block: stop them on the way out and report the lifecycle.

    An operator-driven one-shot command legitimately needs a funnel (K1's full integrity scan opens
    the shard), but nothing in the request path knows a daemon appeared, so the funnel outlived the
    command by its whole idle timeout. This is the block that knows: it yields a record the caller
    can publish, and fills it in on exit with what was started, what was stopped, and whether the
    stop was verified.

    The retirement runs in a ``finally`` and never raises: a scan that failed part-way still started
    a daemon, and losing the original failure behind a cleanup error would hide the reason to look.
    """
    record: dict[str, Any] = {"corpus_id": corpus_id, "starts": [], "started": False,
                              "shutdown": "none"}
    token = _SPAWN_LEDGER.set([])
    try:
        yield record
    finally:
        starts = _SPAWN_LEDGER.get() or []
        _SPAWN_LEDGER.reset(token)
        try:
            record.update(_retire_owned_funnel(corpus_id, starts))
        except Exception as error:  # noqa: BLE001 -- never mask the caller's own outcome
            record.update({"starts": list(starts), "shutdown": "error",
                           "error": f"{type(error).__name__}: {error}"[:300]})


def decode_read_blob(value: Any) -> Any:
    """Funnel reads tag blob columns as ``"b64lob:<base64>"``; ONLY tagged values decode to bytes.
    Untagged strings pass through untouched — a hex lease token or timestamp that merely looks
    like base64 must never turn into bytes."""
    import base64

    if isinstance(value, str) and value.startswith("b64lob:"):
        return base64.b64decode(value[7:].encode("ascii"), validate=True)
    return value
