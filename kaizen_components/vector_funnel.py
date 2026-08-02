"""Per-corpus vector funnel facade and daemon lifecycle (ARC-054/055).

The typed protocol, dispatch, mutation, and shard-file implementations are split by ownership while
this module preserves the public import surface and module entrypoint.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import secrets
import sys
import threading
import time
from pathlib import Path
from typing import Any

from .code_vectors.shard_schema import decode_blob, encode_blob, ensure_shard_schema
from .denials import KaizenDenied
from .orchestration.loopback_support import MAX_LINE_BYTES
from .vector_funnel_contract import (
    BUILD_CONTROL_COLUMNS, BUILD_CONTROL_STATES, BUILD_STATUS_COLUMNS, BUILD_TRANSITIONS,
    CALIBRATION_COLUMNS, CAPACITY_COLUMNS, CHUNK_COLUMNS, CHUNK_ID_REQUEST_ROWS, CHUNK_ROWS,
    CHUNK_VECTOR_ROWS, COMMIT_ROW_LIMIT, CONVERGE_DELETES, DEFAULT_IDLE_SECONDS,
    DELETE_ID_LIMIT, EVIDENCE_NAME_LIMIT, FACT_COLUMNS, FACT_ROWS, FILE_STATUS_COLUMNS,
    FILE_STATUS_ROWS, FILE_STATUS_STATES, FUNNEL_PROTOCOL, IDLE_SECONDS_ENV, ID_PAGE_ROWS,
    INTEGRITY_FACTS, INTERRUPTIBLE_STATES, LOCKFILE_NAME, MAX_VECTOR_DIMENSIONS,
    MUTATION_SCHEMA_VERSION, PIDFILE_NAME, PROFILE_COLUMNS, PROFILE_ROWS, PROFILE_STATES,
    PROFILE_UPDATE_LIMIT, PROFILE_VALIDATE_MODES, PROMOTE_MODES, READ_SCHEMA_VERSION,
    SHARD_PRAGMAS, STATUS_WARNING_ROWS, STORAGE_SUFFIX, STORAGE_WIDTH, TOKEN_NAME,
    UNVERSIONED_OPS, VECTOR_SCOPES, VECTOR_TABLES, WARNING_COLUMNS, _BUILD_CONTROL_SQL,
    _BUILD_STATUS_SQL, _CALIBRATION_FIELDS, _CALIBRATION_SQL, _CHUNK_ALL_ORDER,
    _CHUNK_MODEL_ORDER, _CHUNK_PAGE_SQL, _FACT_CAPACITY_CURSOR, _FACT_CAPACITY_ORDER,
    _FACT_CAPACITY_SQL, _FACT_FILE_STATUS_CURSOR, _FACT_FILE_STATUS_ORDER,
    _FACT_FILE_STATUS_SQL, _FACT_PAYLOAD_WITHOUT_STATUS_CURSOR,
    _FACT_PAYLOAD_WITHOUT_STATUS_ORDER, _FACT_PAYLOAD_WITHOUT_STATUS_SQL,
    _FACT_TYPED_PAYLOAD_CURSOR, _FACT_TYPED_PAYLOAD_ORDER, _FACT_TYPED_PAYLOAD_SQL,
    _FILE_STATUS_CURSOR_SQL, _FILE_STATUS_ORDER_SQL, _FILE_STATUS_PAGE_SQL, _Fields,
    _IDENTITY_MAX_BYTES, _ID_PAGE_ENVELOPE_BYTES, _ID_WIRE_BYTES, _INTERRUPTIBLE_LIST,
    _MUT_ACTIVATE_SQL, _MUT_AWAITING_SQL, _MUT_BUILD_CONTROL_CLAIM_SQL, _MUT_BUILD_FENCE_SQL,
    _MUT_CALIBRATION_SAMPLE_SQL, _MUT_CALIBRATION_SQL, _MUT_CLEANING_SQL,
    _MUT_COMMITTED_BARE_SQL, _MUT_COMMITTED_RESYNC_SQL, _MUT_COMMITTED_SQL,
    _MUT_CONTROL_PRESENT_SQL, _MUT_CONTROL_STATE_SQL, _MUT_DELETE_BY_OWNER_SQL,
    _MUT_DELETE_STATUS_BY_FILE_SQL, _MUT_DEMOTE_SQL, _MUT_EVIDENCE_CHUNK_DELETE_SQL,
    _MUT_EVIDENCE_MODEL_DELETE_SQL, _MUT_FAILED_SQL, _MUT_FAIL_CANDIDATE_SQL,
    _MUT_FENCED_INTERRUPT_SQL, _MUT_FILE_EXPECTED_FROM_STATUS_SQL, _MUT_FILE_STATUS_SQL,
    _MUT_HEARTBEAT_SQL, _MUT_IDLE_SQL, _MUT_INTERRUPT_SQL, _MUT_MAINTENANCE_INTERRUPT_SQL,
    _MUT_PAYLOAD_UPSERT_SQL, _MUT_PROFILE_BOTH_COUNTS_SQL, _MUT_PROFILE_CANDIDATE_SQL,
    _MUT_PROFILE_COUNTS_SQL, _MUT_PROFILE_COVERAGE_SQL, _MUT_PROFILE_EXPECTED_SQL,
    _MUT_PROFILE_HASH_SQL, _MUT_PROFILE_INSERT_SQL, _MUT_PROFILE_KEY_FREE_SQL,
    _MUT_PROFILE_READY_SQL, _MUT_PROFILE_STATE_ABSENT_SQL, _MUT_PROFILE_STATE_SQL,
    _MUT_PROFILE_STORAGE_SQL, _MUT_PROFILE_UNFAIL_SQL, _MUT_PROFILE_VALIDATED_SQL,
    _MUT_PROJECTION_SQL, _MUT_PRUNE_PAYLOAD_SQL, _MUT_PRUNE_STATUS_SQL,
    _MUT_RESTORE_ACTIVE_SQL, _MUT_RETIRE_SQL, _MUT_SMOKE_FAILED_SQL, _MUT_SMOKE_SQL,
    _MUT_STRAY_PAYLOAD_SQL, _MUT_SWEEP_DELETE_SQL, _MUT_WATERMARK_ADVANCE_SQL,
    _MUT_WATERMARK_UNMOVED_SQL, _NEW_PROFILE_FIELDS, _NEXT_PROFILE_KEY_SQL, _OWNER_COLUMN,
    _PROFILE_FILTER_SQL, _PROFILE_PAGE_SQL, _PROJECTION_FIELDS, _SELF_SMOKE_SQL,
    _WARNING_PAGE_SQL, _WATERMARK_SQL, _configure_connection_temp, _deny, _page_rows,
    _placeholders, _precondition, _read_cursor, _read_field, _read_flag, _read_id_set,
    _read_int, _read_limit, _read_text, _read_text_set, _require_mutation_schema,
    _require_read_schema, _wire, id_page_rows,
)
from .vector_funnel_dispatch import FunnelDispatchMixin
from .vector_funnel_files import (
    FunnelFileMixin,
    RETIRED_SUFFIX,
    SHARD_FILE_NAME_LIMIT,
    SHARD_SIDECAR_SUFFIXES,
    STAGING_SUFFIX,
    SWAP_JOURNAL_SUFFIX,
    _discard_shard_copy,
    _move_quietly,
    _record_swap_intent,
    _reserved_shard_name,
    _shard_file_name,
    _swap_journal,
    _unlink_quietly,
    _verify_shard_copy,
    discard_stale_staging,
    resolve_swap_journal,
    sweep_retired_shards,
)
from .vector_funnel_mutations import FunnelMutationMixin

# Kept literal here because recovery planning intentionally verifies these values without importing
# the funnel dependency graph.
PIDFILE_NAME = "funnel.json"
LOCKFILE_NAME = "funnel.lock"


class FunnelService(FunnelFileMixin, FunnelMutationMixin, FunnelDispatchMixin):
    """Compatible public service assembled from the three bounded implementation surfaces."""

    def id_page_rows_limit(self) -> int:
        """Read the facade value so existing diagnostic/test overrides retain their exact seam."""
        return ID_PAGE_ROWS


def _write_owner_only(path: Path, text: str) -> None:
    """Publish ``text`` at ``path`` readable only by the owner (P-06c).

    POSIX applies the mode through ``os.open`` at creation rather than a later ``chmod``: the token
    written here authenticates every funnel op, the loopback TCP fallback has no peer-uid check to
    contain it, and a create-then-harden sequence leaves the secret umask-readable for the window
    in between. ``O_EXCL`` over a prior unlink is what keeps the mode load-bearing â€” ``os.open``
    honours the mode argument only when it creates the file, so a stale token left by a hard-killed
    funnel would otherwise donate its own wider mode to the successor.

    Windows has no mode bits; the file inherits the runtime directory's ACL under the gitignored
    ``AI/runtime`` tree, the same reliance the engine's endpoint file documents at
    ``orchestration/loopback_transport/client_transport.py:198-204``.
    """
    path.unlink(missing_ok=True)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
        stream.write(text)


def _claim_lifetime_lock(runtime_dir: Path) -> tuple[Any, Any]:
    """Claim the per-corpus lifetime lock, or return ``(None, None)`` when a funnel already holds it.

    The lock is a real OS lock on a persistent handle-anchored file, the same primitive the engine's
    own single-instance claim uses (``orchestration/supervision/lifecycle.py``). Two properties are
    the whole point: the claim is atomic, so two simultaneous starts cannot both win; and the kernel
    drops it when the holder exits however it exits, so no cleanup step and no liveness heuristic
    stands between a dead owner and its successor.
    """
    from .orchestration.workspace_path_authority import WorkspacePathAuthority, WorkspacePathError

    try:
        authority = WorkspacePathAuthority(runtime_dir)
    except (OSError, WorkspacePathError):
        return None, None
    try:
        return authority, authority.acquire_process_lock(LOCKFILE_NAME)
    except (OSError, WorkspacePathError):
        authority.close()
        return None, None


def _identity_payload(corpus_id: str, corpus_type: str, nonce: str, token: str,
                      endpoint: str | None, started_at: str,
                      start_id: str | None = None) -> dict[str, Any]:
    """Build the published identity: format, corpus, pid, nonce, token fingerprint, endpoint, start.

    The token itself never appears here â€” only its SHA-256 â€” so the identity file stays readable
    evidence while the secret stays in the owner-only token file.

    ``start_id`` is the label whoever launched this funnel handed it, echoed back so that launcher â€”
    and only that launcher â€” can recognise the daemon as its own. It is deliberately NOT the pid: a
    Windows venv ``python.exe`` is a launcher stub that runs the real interpreter as a further
    process, so the pid a spawner observes is not the pid that ends up holding the shard, and the
    same is true of any POSIX double-fork. It is not a credential either â€” the owner-only token still
    authorizes every op, and the shutdown handshake still turns on the unpublished per-run nonce.
    ``None`` when nobody claimed the start, which is what keeps an unclaimed funnel unownable.
    """
    return {
        "format": FUNNEL_PROTOCOL,
        "corpus_id": corpus_id,
        "corpus_type": corpus_type,
        "pid": os.getpid(),
        "nonce": nonce,
        "start_id": start_id,
        "token_sha256": hashlib.sha256(token.encode("utf-8")).hexdigest(),
        "endpoint": endpoint,
        "started_at": started_at,
    }


def _publish_identity(authority: Any, runtime_dir: Path, payload: dict[str, Any]) -> bytes:
    """Atomically replace the identity file under the held lock; return the exact bytes published."""
    from .orchestration.workspace_path_authority import WorkspacePathError

    data = json.dumps(payload, sort_keys=True).encode("utf-8")
    previous = None
    if authority.identity(PIDFILE_NAME) is not None:
        try:
            previous = authority.read(PIDFILE_NAME, _IDENTITY_MAX_BYTES)
        except WorkspacePathError:
            # An unreadable or oversized predecessor file cannot be reproved, and under our lock no
            # live owner can be behind it: discard it rather than refusing to start forever.
            (runtime_dir / PIDFILE_NAME).unlink(missing_ok=True)
    authority.atomic_replace(PIDFILE_NAME, data, expected=previous, max_bytes=_IDENTITY_MAX_BYTES)
    return data


def _retire_identity(authority: Any, published: bytes) -> None:
    """Remove the identity file only while it still holds the exact bytes this funnel published."""
    from .orchestration.workspace_path_authority import WorkspacePathError

    try:
        authority.unlink_exact(
            PIDFILE_NAME, sha256=hashlib.sha256(published).hexdigest(),
            size=len(published), max_bytes=_IDENTITY_MAX_BYTES,
        )
    except (OSError, WorkspacePathError):
        pass


def read_identity(runtime_dir: Path) -> dict[str, Any] | None:
    """Return the published funnel identity, or None when absent, malformed, or a foreign format."""
    try:
        data = json.loads((runtime_dir / PIDFILE_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    try:
        readable = int(data.get("format")) == FUNNEL_PROTOCOL
    except (TypeError, ValueError):
        return None
    return data if readable else None


def identity_agrees(identity: dict[str, Any] | None, reply: dict[str, Any] | None, corpus_id: str,
                    *, token: str | None = None) -> bool:
    """True only when a ping reply and the published identity name the SAME funnel for this corpus.

    Every field is load-bearing: the protocol decides whether the two sides even mean the same
    things, the corpus catches a client pointed at the wrong runtime directory, the nonce catches a
    successor that reused its predecessor's pid, the pid catches an identity file that outlived its
    owner, and the token fingerprint catches a token file and an identity file from different runs.
    """
    if not identity or not reply or reply.get("status") != "OK":
        return False
    nonce = identity.get("nonce")
    if not nonce or reply.get("nonce") != nonce:
        return False
    if reply.get("protocol") != FUNNEL_PROTOCOL or identity.get("format") != FUNNEL_PROTOCOL:
        return False
    if identity.get("corpus_id") != corpus_id or reply.get("corpus_id") != corpus_id:
        return False
    if reply.get("pid") != identity.get("pid"):
        return False
    if token is not None:
        fingerprint = identity.get("token_sha256")
        if not fingerprint or hashlib.sha256(token.encode("utf-8")).hexdigest() != fingerprint:
            return False
    return True


def run_funnel(corpus_id: str, start_id: str | None = None) -> int:
    """Daemon body: claim the lifetime lock, bind, serve until idle or shutdown, then clean up.

    The lock is claimed before the corpus row is read and before the shard is opened, and released
    only after the endpoint, shard, registry row, token, and identity file are gone. A second opener
    therefore loses at the lock rather than at a pidfile read, and never reaches the shard at all.

    ``start_id`` is republished in the identity file so the launcher can recognise this daemon later;
    a funnel that wins the lifetime lock publishes ITS OWN label, so the loser of a start race is
    never mistaken for the winner.
    """
    from .code_vectors import status_projection
    from .orchestration.loopback import LoopbackServer
    from .vector_registry import corpus_row, funnel_runtime_dir, record_funnel, shard_file

    runtime_dir = funnel_runtime_dir(corpus_id)
    runtime_dir.mkdir(parents=True, exist_ok=True)
    authority, lock = _claim_lifetime_lock(runtime_dir)
    if lock is None:
        incumbent = read_identity(runtime_dir) or {}
        print(json.dumps({"status": "DENIED", "code": "DENIED_VECTOR_FUNNEL_LIVE",
                          "corpus_id": corpus_id, "pid": incumbent.get("pid"),
                          "nonce": incumbent.get("nonce")}), file=sys.stderr)
        return 2

    service = None
    server = None
    published: bytes | None = None
    try:
        row = corpus_row(corpus_id)
        shard = shard_file(row)
        # Resolve any interrupted cutover BEFORE the shard is opened. Order is the property:
        # ``FunnelService`` CREATES a missing shard, so a resolver that ran after it would find a
        # shard present, conclude there was nothing to recover, and delete the retired copy as
        # litter â€” at the one boundary where that copy is the corpus's only database. This is also
        # the first process that CAN delete real litter, because the delete-pending handle belonged
        # to the funnel that made it. The journal goes first: it NAMES the retired file, so it
        # settles the case the name-based sweep can only decline.
        resolve_swap_journal(shard)
        residue = sweep_retired_shards(shard)
        discard_stale_staging(shard)
        if residue["pending"] and not shard.exists():
            # Neither the journal nor a single unambiguous candidate could name the corpus. Opening
            # anyway would create an empty shard and serve a healthy-looking corpus of zero vectors,
            # which is how an interrupted cutover becomes silent data loss; every artefact is still
            # on disk, so refusing to start is what keeps it recoverable by the owner.
            print(json.dumps({"status": "DENIED", "code": "DENIED_VECTOR_SHARD_UNRESOLVED",
                              "corpus_id": corpus_id, "shard": str(shard),
                              "candidates": residue["pending"]}), file=sys.stderr)
            return 2
        service = FunnelService(corpus_id, str(row["corpus_type"]), shard)
        token = secrets.token_hex(16)
        _write_owner_only(runtime_dir / TOKEN_NAME, token)
        started_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        # The shard path is the synthetic per-corpus root: pipe/socket names derive from it, so every
        # funnel (and the engine daemon) binds a distinct owner-only endpoint.
        server = LoopbackServer(shard, runtime_dir, token, service.handle)
        server.start()
        # Published after the bind so the identity can name the endpoint a client will actually
        # reach; until then there is no answer to authenticate anyway.
        published = _publish_identity(authority, runtime_dir, _identity_payload(
            corpus_id, service.corpus_type, service.nonce, token,
            getattr(server, "transport", None), started_at, start_id))
        try:
            record_funnel(corpus_id, os.getpid(), started_at)
        except Exception:
            pass  # a busy control DB must never kill the funnel; the held lock remains authoritative
        # The projection's copy of the identity (task 7.1), so a status read that must not start a
        # funnel can still say which process was last seen holding this corpus. Evidence only: the
        # lock and the published identity file above stay the sole authority for adoption and
        # termination, and the projection marks its copy non-authoritative whatever its age. The
        # endpoint and the token fingerprint stay in that identity file -- one is an absolute path,
        # the other a credential, and neither belongs in a durable row a status payload renders.
        status_projection.record_funnel_identity(
            corpus_id, pid=os.getpid(), nonce=service.nonce, observed_at=started_at)
        idle_limit = float(os.environ.get(IDLE_SECONDS_ENV) or DEFAULT_IDLE_SECONDS)
        pidfile = runtime_dir / PIDFILE_NAME
        while not service.stop_event.is_set():
            time.sleep(1.0)
            if time.monotonic() - service.last_op > idle_limit:
                break
            # Orphan guard: a deleted runtime dir or identity file (torn-down test plane, cleaned
            # workspace) means nobody can reach this funnel again â€” exit immediately.
            if not pidfile.is_file():
                break
    finally:
        if server is not None:
            server.stop()
        if service is not None:
            service.close()
        try:
            record_funnel(corpus_id, None, None)
        except Exception:
            pass
        # Cleared, not left behind: a retired funnel's pid is reused by the operating system, and a
        # row still naming it is how a stale identity ends up authorizing a kill.
        status_projection.record_funnel_identity(corpus_id, pid=None, nonce=None)
        if published is not None:
            _retire_identity(authority, published)
        try:
            (runtime_dir / TOKEN_NAME).unlink()
        except OSError:
            pass
        lock.close()
        authority.close()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Agent Kaizen per-corpus vector funnel daemon")
    parser.add_argument("--corpus", required=True, help="corpus_id registered in vector_corpora")
    parser.add_argument("--start-id", default=None,
                        help="launcher's ownership label, republished in the identity file")
    args = parser.parse_args(argv)
    return run_funnel(args.corpus, args.start_id)


if __name__ == "__main__":
    raise SystemExit(main())
