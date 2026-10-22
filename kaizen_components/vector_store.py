"""vector_store: the sole client seam to vector data, with confirm/trigger + typed ops.

Every vector read or write in the engine routes through here. The seam confirms a live funnel for
the corpus (pidfile + ping), spawns one on demand when absent, and speaks the funnel's
loopback ops. No module other than vector_funnel may open a shard file; this module never opens
one itself.
"""

from __future__ import annotations

from kaizen_components.language_text import word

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
from .denial_display import attach_denial
from .vector_presentation import request_for, response_action, restore_response
from .code_vectors.shard_schema import decode_blob, encode_blob

_SPAWN_WAIT_SECONDS = 8.0
_REQUEST_TIMEOUT = 30.0
# Ids per ``vector/chunk-read`` request. The funnel refuses a list longer than the page it would
# answer with, so the client batches to a value it knows is under that cap rather than discovering
# the refusal at corpus scale.
_CHUNK_READ_IDS = 256
# Past the funnel's own 1.0 s stop tick (``vector_funnel.run_funnel``) plus its bounded cleanup and
# interpreter teardown. The verification must WAIT for the exit, never sample once for it.
_FUNNEL_EXIT_WAIT_SECONDS = 15.0

# Start ids minted inside the innermost ``funnel_lifecycle`` block, or None when no block is open. A
# context variable rather than a module global so a nested or concurrent scan sees only its own
# starts; a thread that starts a funnel without entering the block records nothing, which fails in
# the safe direction (an unclaimed funnel is left running).
_SPAWN_LEDGER: ContextVar[list[str] | None] = ContextVar("kaizen_funnel_spawn_ledger", default=None)

READ_ONLY_OPS = frozenset(
    {
        "vector/status",
        "vector/search",
        "vector/id-page",
        "vector/status-projection",
        "vector/build-state",
        "vector/profile-read",
        "vector/file-status-page",
        "vector/chunk-read",
        "vector/integrity-facts",
        "vector/self-smoke",
        "vector/pragma",
        "vector/test-run-read",
    }
)
STARTING_MUTATION_OPS = frozenset(
    {
        "vector/upsert",
        "vector/build-commit",
        "vector/test-embed-commit",
        "vector/build-rollback",
        "vector/build-prepare",
        "vector/build-transition",
        "vector/build-expectations",
        "vector/file-status-write",
        "vector/calibration-sample",
        "vector/profile-validate",
        "vector/profile-counts",
        "vector/promote",
        "vector/profile-prune",
        "vector/chunk-register",
        "vector/maintenance-apply",
        "vector/converge",
        "vector/swap",
        "vector/test-append",
    }
)


def _send(corpus_id: str, op: str, args: dict[str, Any], *, timeout: float = _REQUEST_TIMEOUT,
          shard_path: Any = None) -> dict[str, Any]:
    """One loopback request to the corpus funnel; ConnectionError when no funnel is listening.

    ``shard_path`` supplies the synthetic transport root directly instead of resolving it through
    ``corpus_row``. The backup needs that: ``corpus_row`` reads the control database through ``fetch_one``,
    whose first statement is ``ensure_schema()``, and a backup has to work on precisely the
    databases that write gate refuses.
    """
    from .orchestration.loopback import send_request
    from .vector_registry import corpus_row, funnel_runtime_dir, shard_file

    root = pathlib_Path(shard_path) if shard_path is not None else shard_file(corpus_row(corpus_id))
    runtime_dir = funnel_runtime_dir(corpus_id)
    token_file = runtime_dir / "funnel.token"
    if not token_file.is_file():
        raise ConnectionError("no funnel token present")
    token = token_file.read_text(encoding="utf-8").strip()
    request = request_for({"op": op, "token": token, "args": args, "epoch": 0})
    response = send_request(root, runtime_dir, request, timeout=timeout)
    return restore_response(request, response)


def _spawn_funnel(corpus_id: str) -> str:
    """Detached, windowless spawn of the corpus funnel daemon; returns the start id it was given.

    cwd is the selected project's data root, so the daemon's import selects this process's project,
    and the engine root leads its import path (paths.child_environment), so ``-m kaizen_components...``
    resolves the package from a data root that holds no code. The daemon runs from the engine tree and
    stores in the selected project's data plane.

    The env is composed, never inherited: the daemon that spawns a funnel may hold the selected
    provider's credential, and the funnel needs none of it (it stores caller-supplied vectors and
    never calls an embedding backend).

    Each start carries a fresh label that the daemon republishes in its identity file, which is how a
    caller later recognises the funnel it started (``funnel_lifecycle``). The label, not the pid:
    ``Popen.pid`` names the process we launched, and on Windows a venv ``python.exe`` is a launcher
    stub that runs the real interpreter as a further process, so the pid holding the shard is not the
    one we saw. The label is minted AND recorded here because this is the single place a funnel comes
    into existence; an ownership claim built at a call site could be bypassed by a future caller."""
    from .orchestration.children import compose_child_env
    from .paths import DATA_ROOT, child_environment

    kwargs: dict[str, Any] = {
        "cwd": str(DATA_ROOT),
        "env": child_environment(compose_child_env()),
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
    }
    if os.name == "nt":
        # CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP: EXT-242 funnels are background utility
        # daemons, so no console window may appear. CREATE_NO_WINDOW must NOT be combined with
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
    """Use an existing funnel for reads; start only for mutations or an explicit lifecycle."""
    payload = args or {}
    lifecycle_owned_read = op in READ_ONLY_OPS and _SPAWN_LEDGER.get() is not None
    if op in READ_ONLY_OPS:
        try:
            return _send(corpus_id, op, payload)
        except KaizenDenied as error:
            return {
                "status": "NOT_EVALUATED",
                "code": "VECTOR_FUNNEL_UNAVAILABLE",
                "available": False,
                "evaluated": False,
                "corpus_id": corpus_id,
                "op": op,
                "reason": type(error).__name__,
            }
        except (ConnectionError, OSError) as error:
            if not lifecycle_owned_read:
                return {
                    "status": "NOT_EVALUATED",
                    "code": "VECTOR_FUNNEL_UNAVAILABLE",
                    "available": False,
                    "evaluated": False,
                    "corpus_id": corpus_id,
                    "op": op,
                    "reason": type(error).__name__,
                }
    if op not in STARTING_MUTATION_OPS and not lifecycle_owned_read:
        return {
            "status": "DENIED",
            "code": "DENIED_VECTOR_OP_UNKNOWN",
            "corpus_id": corpus_id,
            "op": op,
        }
    if op in STARTING_MUTATION_OPS:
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
         "required_action": word('core.manage.storage.funnel_unavailable')},
        exit_code=1,
    ) from last_error


def _ok(response: dict[str, Any], corpus_id: str, op: str) -> dict[str, Any]:
    if response.get("status") != "OK":
        raise attach_denial(KaizenDenied(
            str(response.get("code") or "DENIED_VECTOR_OP_FAILED"),
            {"corpus_id": corpus_id, "op": op,
             **{k: v for k, v in response.items() if k not in ("status", "code")}},
            exit_code=2,
        ), required_action=response_action(response))
    return response


# --- typed surface (the nine caller families use exactly these) ---------------------------------

def search(corpus_id: str, *, vector: bytes, limit: int = 20, **filters: Any) -> list[dict[str, Any]]:
    """Rank by cosine distance inside the funnel; returns [{id, distance}]."""
    response = _ok(request(corpus_id, "vector/search",
                           {"vector_b64": encode_blob(vector), "limit": limit, **filters}), corpus_id, "vector/search")
    return list(response.get("results") or [])


def upsert(corpus_id: str, rows: list[dict[str, Any]], *, mode: str = "replace", **scope: Any) -> int:
    """Serialized in-place incremental writes through the funnel (KAI-323)."""
    response = _ok(request(corpus_id, "vector/upsert", {"rows": rows, "mode": mode, **scope}), corpus_id, "vector/upsert")
    return int(response.get("rows") or 0)


def status(corpus_id: str) -> dict[str, Any]:
    return _ok(request(corpus_id, "vector/status", {}), corpus_id, "vector/status")


def iter_shard_id_pages(corpus_id: str, *, scope: str, storage: str = "float32",
                        profile_key: int | None = None,
                        page_size: int | None = None) -> Iterator[list[int]]:
    """Yield keyset-ordered pages of DISTINCT owner ids from a vector payload table.

    One unbounded ``SELECT chunk_id FROM ...`` stops working once a build covers the corpus: the
    response outgrows ``MAX_LINE_BYTES`` and the transport REPLACES the frame with
    PAYLOAD_TOO_LARGE, so the caller is denied outright rather than short-read. This pages instead,
    and yields each page rather than a finished set so the caller can fold it away (a count, a
    diff), because fixing the frame while still accumulating every id in memory would be no fix.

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


# --- typed read surface ---------------------------------------------------------------
#
# Each wrapper below names a FACT and gets back named columns. No caller assembles SQL, names a
# table, or supplies a filter clause; the funnel owns every identifier and every bound. The paging
# wrappers yield a page at a time rather than a finished list for the reason ``iter_shard_id_pages``
# states: a caller that must fold a corpus-scale answer away cannot be handed all of it.


def _typed_read(corpus_id: str, op: str, args: dict[str, Any]) -> dict[str, Any]:
    """One typed funnel read, stamped with this engine's read-parameter schema version.

    The version is stamped HERE rather than at each call site: KAI-326 requires a versioned
    parameter schema and no compatibility fallback is permitted, so exactly one place may
    decide what version a request claims, and a client that has not been rebuilt is denied rather
    than served.
    """
    from .vector_funnel import READ_SCHEMA_VERSION

    return _ok(request(corpus_id, op, {"schema": READ_SCHEMA_VERSION, **args}), corpus_id, op)


def _named(columns: list[str], row: list[Any]) -> dict[str, Any]:
    """Pair a typed read's column names with one row, decoding any tagged blob."""
    return {name: decode_read_blob(value) for name, value in zip(columns, row)}


def status_projection(corpus_id: str, *, limit: int = 16) -> dict[str, Any]:
    """Bell warnings, the build row, and the maintenance applied revision from ONE funnel request.

    A status read must not prolong a funnel, so the count of round trips is part of the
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
    """The build-control singleton, the maintenance applied revision, and one storage-calibration row."""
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
    payload count arrives on the row rather than from a second read, so a caller's loop pays no
    per-profile round trip.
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


def chunks_for_file(corpus_id: str, file_id: int) -> list[dict[str, Any]]:
    """Every registered chunk of one file, in id order.

    One file's blocks fit one page by construction: the register op caps a file at far fewer chunks
    than a page holds, so this is a read, not a walk.
    """
    response = _typed_read(corpus_id, "vector/chunk-read", {"file_id": int(file_id)})
    columns = list(response.get("columns") or [])
    return [_named(columns, row) for row in (response.get("rows") or [])]


def chunks_by_id(corpus_id: str, ids: list[int]) -> dict[int, dict[str, Any]]:
    """Resolve a set of chunk ids to their file and span, keyed by id.

    A search hit carries an id and nothing else, so this is what turns ranked ids back into
    something a reader can open. An id with no row is absent from the answer rather than faked.
    """
    if not ids:
        return {}
    resolved: dict[int, dict[str, Any]] = {}
    for start in range(0, len(ids), _CHUNK_READ_IDS):
        batch = [int(value) for value in ids[start:start + _CHUNK_READ_IDS]]
        response = _typed_read(corpus_id, "vector/chunk-read", {"ids": batch})
        columns = list(response.get("columns") or [])
        for row in (response.get("rows") or []):
            named = _named(columns, row)
            resolved[int(named["chunk_id"])] = named
    return resolved


def iter_chunk_pages(corpus_id: str, *, page_size: int | None = None) -> Iterator[list[dict[str, Any]]]:
    """Yield keyset-ordered pages of the whole chunk registry, for a scan that owns no file.

    Termination is an EMPTY page, never a short one, for the reason the id page states: the funnel
    clamps to its own frame-derived cap, so a page length is not a fact about the table's end.
    """
    after: list[Any] | None = None
    while True:
        args: dict[str, Any] = {}
        if page_size is not None:
            args["limit"] = int(page_size)
        if after is not None:
            args["after"] = after
        response = _typed_read(corpus_id, "vector/chunk-read", args)
        rows = list(response.get("rows") or [])
        if not rows:
            return
        columns = list(response.get("columns") or [])
        yield [_named(columns, row) for row in rows]
        after = [rows[-1][0]]


def iter_integrity_facts(corpus_id: str, *, fact: str, scope: str | None = None,
                         storage: str | None = None,
                         page_size: int | None = None) -> Iterator[list[dict[str, Any]]]:
    """Yield keyset-ordered pages of one named integrity vector-plane fact.

    The legs this replaces materialised every violating row into a single response. At corpus scale
    the transport REFUSES that frame rather than truncating it, so the scan failed outright; folding
    each page to a count and a six-row sample is what keeps the integrity scan working on a covered repository.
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


def self_smoke(corpus_id: str, *, scope: str, profile_key: int, storage: str) -> dict[str, Any]:
    """One native cosine self-distance sample from a profile's payload.

    Returns ``{"owner_id": id|None, "self_distance": float|None}``. ``None`` means the op sampled no
    row. That is an abstention only where the profile genuinely holds no payload; where the caller
    knows payload exists, it is a gate that has stopped answering and must be read as a FAILURE;
    reading the two the same way is what lets a blinded op disable a smoke test in silence.
    """
    return _typed_read(corpus_id, "vector/self-smoke", {
        "scope": scope, "storage": storage, "profile_key": int(profile_key)})


def read_test_run(corpus_id: str, *, run_id: str) -> list[dict[str, Any]]:
    """Read one retained vector test run through the fixed internal projection."""

    response = _typed_read(corpus_id, "vector/test-run-read", {"run_id": run_id})
    rows: list[dict[str, Any]] = []
    for source in response.get("rows") or []:
        row = dict(source)
        tagged = row.pop("payload_blob_b64", None)
        row["payload_blob"] = None if tagged is None else decode_blob(str(tagged))
        rows.append(row)
    return rows


# --- typed mutation surface -----------------------------------------------------------
#
# The write half of the typed seam. No caller assembles SQL, names a table, or supplies a filter
# clause; a PRECONDITION is a typed field too, and the funnel tests it inside the same transaction
# that carries the writes it authorizes. Every wrapper below returns after commit or rollback, never
# in between.


def _typed_mutation(corpus_id: str, op: str, args: dict[str, Any]) -> dict[str, Any]:
    """One typed funnel mutation, stamped with this engine's mutation-parameter schema version.

    Stamped HERE rather than at each call site, for the reason ``_typed_read`` states: KAI-326
    requires a versioned parameter schema and no compatibility fallback is permitted, so
    exactly one place decides what version a request claims and an unrebuilt client is denied.
    """
    from .vector_funnel import MUTATION_SCHEMA_VERSION

    return _ok(request(corpus_id, op, {"schema": MUTATION_SCHEMA_VERSION, **args}), corpus_id, op)


def append_test_row(
    corpus_id: str,
    *,
    run_id: str,
    sequence_no: int,
    record_kind: str,
    datum_kind: str,
    datum_key: str,
    producer: str,
    payload_json: Any | None = None,
    payload_blob: bytes | None = None,
    created_at: str | None = None,
) -> dict[str, Any]:
    """Append one retained vector test row; callers cannot supply SQL or identifiers."""

    args: dict[str, Any] = {
        "run_id": run_id,
        "sequence_no": int(sequence_no),
        "record_kind": record_kind,
        "datum_kind": datum_kind,
        "datum_key": datum_key,
        "producer": producer,
        "payload_json": payload_json,
        "payload_blob_b64": None if payload_blob is None else encode_blob(payload_blob),
        "created_at": created_at,
    }
    return dict(_typed_mutation(corpus_id, "vector/test-append", args).get("row") or {})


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


def test_embed_commit(corpus_id: str, *, scope: str, profile_key: int, revision: int,
                      lease_token: str, checked_at: str, lease_expires_at: str,
                      rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Commit test-run vectors behind the build fence, into the shard's test table only.

    ``rows`` is ``[{"path": str, "line_start": int, "line_end": int, "vector": [float, ...]}]``.
    The answer carries the rows committed, the test rows the profile and scope now hold, and the
    rows the scope's payload table holds for the profile, which a test run leaves as they were.
    """
    return _typed_mutation(corpus_id, "vector/test-embed-commit", {
        "scope": scope, "profile_key": int(profile_key), "revision": int(revision),
        "lease_token": lease_token, "checked_at": checked_at,
        "lease_expires_at": lease_expires_at, "rows": rows,
    })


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
    """Move the build-control singleton to ``interrupted``, ``failed``, ``cleaning``, or ``idle``."""
    response = _typed_mutation(corpus_id, "vector/build-transition", {
        "to": to, "checked_at": checked_at, "error_code": error_code,
        "fail_candidate_profiles": bool(fail_candidate_profiles),
    })
    return int(response.get("rows") or 0)


def build_expectations(corpus_id: str, *, file_profile_key: int, chunk_profile_key: int,
                       chunk_expected_vector_count: int, checked_at: str) -> None:
    """Restamp both profiles' whole-corpus expectations after an unbounded generation pass."""
    _typed_mutation(corpus_id, "vector/build-expectations", {
        "file_profile_key": int(file_profile_key), "chunk_profile_key": int(chunk_profile_key),
        "chunk_expected_vector_count": int(chunk_expected_vector_count), "checked_at": checked_at,
    })


def funnel_is_live(corpus_id: str) -> bool:
    """True iff the corpus's published funnel currently answers for it (no spawn side effect).

    A bare ``OK`` proves only that something answered on that endpoint, so the verdict is taken
    from identity agreement between the published identity file and the ``ping`` reply. One
    deliberate fallback keeps the predicate fail-safe for a caller that would act destructively on
    False: an answer with no published identity to compare against counts as live. A funnel that
    contradicts the corpus's own published identity is refused, because under the lifetime lock that
    state means the identity file does not describe the process holding the shard, so the published
    owner is genuinely not live.

    No caller may treat this as permission to touch a shard: the gap between the verdict and a
    ``copy2`` is a TOCTOU a starting funnel can walk through, so the backup decides on the funnel's
    own lifetime lock (``database_lifecycle/backup_snapshot.snapshot_shards``).
    This predicate reports; it does not exclude.
    """
    from .vector_store_lifecycle import funnel_is_live as implementation

    return implementation(corpus_id, send=_send)


def _request_shutdown(corpus_id: str, nonce: str | None) -> dict[str, Any]:
    """One shutdown request; an unreachable funnel becomes a coded answer rather than an exception."""
    from .vector_store_lifecycle import request_shutdown

    return request_shutdown(corpus_id, nonce, send=_send)


def shutdown(corpus_id: str, *, nonce: str | None = None) -> bool:
    """Ask a live funnel to stop (idle cleanup path also exists); False when none is listening.

    ``nonce`` names the exact funnel RUN to stop. Every funnel mints one per run and publishes it in
    its identity file (``vector_funnel.FunnelService.nonce``), and the funnel refuses a shutdown that
    names a different one, so a request that arrives after its intended target already exited kills
    the successor's predecessor rather than the successor. Without a nonce this stays the operator's
    "stop whatever holds this corpus".
    """
    return _request_shutdown(corpus_id, nonce).get("status") == "OK"


def _registry_funnel_cleared(corpus_id: str) -> bool | None:
    """Whether ``vector_corpora.funnel_pid`` is clear; None when the registry could not be read.

    Reported, never asserted: ``run_funnel``'s cleanup runs ``record_funnel(corpus_id, None, None)``
    inside a ``try/except`` it is allowed to lose, precisely so a busy control database cannot keep a
    funnel alive. The cleanup a stopped funnel does guarantee is the process, the identity file, and
    the token, all released under the lifetime lock.
    """
    from .vector_store_lifecycle import registry_funnel_cleared

    return registry_funnel_cleared(corpus_id)


def _retire_owned_funnel(corpus_id: str, starts: list[str]) -> dict[str, Any]:
    """Stop the funnel THIS block started, if it is still the one serving, and prove it went away.

    Ownership is the start label the funnel republishes, not "nothing was live before and something
    is live now". A before/after liveness probe cannot tell our funnel from one a concurrent operator
    started in the same window, and it is wrong in the case that matters most: when two starts race,
    the loser exits on the lifetime lock (``vector_funnel.run_funnel``) while its ``_send`` succeeds
    against the winner. The winner publishes its OWN label, so that case resolves correctly here:
    the incumbent is somebody else's and we leave it alone.
    """
    from .vector_store_lifecycle import retire_owned_funnel

    return retire_owned_funnel(
        corpus_id, starts, request_shutdown_fn=_request_shutdown,
        registry_check=_registry_funnel_cleared, exit_wait_seconds=_FUNNEL_EXIT_WAIT_SECONDS)


@contextlib.contextmanager
def funnel_lifecycle(corpus_id: str) -> Iterator[dict[str, Any]]:
    """Own the funnels started inside this block: stop them on the way out and report the lifecycle.

    An operator-driven one-shot command legitimately needs a funnel (the full integrity scan opens
    the shard), but nothing in the request path knows a daemon appeared, so the funnel outlived the
    command by its whole idle timeout. This is the block that knows: it yields a record the caller
    can publish, and fills it in on exit with what was started, what was stopped, and whether the
    stop was verified.

    The retirement runs in a ``finally`` and never raises: a scan that failed part-way still started
    a daemon, and losing the original failure behind a cleanup error would hide the reason to look.
    """
    from .vector_store_lifecycle import funnel_lifecycle as implementation

    with implementation(corpus_id, spawn_ledger=_SPAWN_LEDGER,
                        retire=_retire_owned_funnel) as record:
        yield record


def decode_read_blob(value: Any) -> Any:
    """Funnel reads tag blob columns as ``"b64lob:<base64>"``; ONLY tagged values decode to bytes.
    Untagged strings pass through untouched, because a hex lease token or timestamp that merely looks
    like base64 must never turn into bytes."""
    import base64

    if isinstance(value, str) and value.startswith("b64lob:"):
        return base64.b64decode(value[7:].encode("ascii"), validate=True)
    return value
