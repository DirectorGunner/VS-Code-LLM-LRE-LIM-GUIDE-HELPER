"""Per-corpus vector funnel daemon (ARC-054/055): the ONE process that opens a corpus shard.

Spawned on demand by vector_store at the first vector operation, it serves loopback ops over the
same owner-only transport the engine uses (a per-corpus synthetic root keeps pipe/socket names
distinct), refuses second openers by holding one per-corpus OS lock for its whole lifetime,
self-shuts down after an idle timeout with bounded cleanup, and records its endpoint facts in the
corpus registry. Its identity file is evidence about the owner, never the ownership claim itself:
the lock is what a second opener loses to, and the kernel releases it when its holder dies, so a
stale file naming a recycled-but-live pid can neither block a successor nor impersonate one. The
GIL spike showed
pyturso holds the GIL during ranking, so one lock serializes shard work — parallelism is the
one-funnel-per-corpus topology itself, never in-funnel threads.

Entry: ``python -m kaizen_components.vector_funnel --corpus <id>`` (kaizen internals only —
agent hosts never invoke this directly; ARC-049 keeps kaizen.py the host write chokepoint).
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

from .denials import KaizenDenied
from .code_vectors.shard_schema import decode_blob, encode_blob, ensure_shard_schema
from .orchestration.loopback_support import MAX_LINE_BYTES

IDLE_SECONDS_ENV = "KAIZEN_VECTOR_IDLE_SECONDS"
DEFAULT_IDLE_SECONDS = 300.0
PIDFILE_NAME = "funnel.json"
TOKEN_NAME = "funnel.token"
LOCKFILE_NAME = "funnel.lock"
# Wire version for the identity file, the ping reply, AND every request: a client that cannot read
# the file cannot authenticate the answer either, and one that speaks a different request contract
# must not be served at all, so one number governs the whole handshake.
#
# 2 — plan task 6.3 removed ``vector/exec``, ``vector/table-read`` and ``vector/table-write``. A
#     client built for 1 believes the funnel accepts SQL text, a free-form filter clause and a
#     caller-chosen table; ARC-064 forbids all three and forbids retaining a compatibility path for
#     them, so such a client is refused outright rather than told its operation name is unknown.
FUNNEL_PROTOCOL = 2
_IDENTITY_MAX_BYTES = 4096

# The two ops that answer a request carrying no protocol version, and nothing else does. ``ping`` is
# how a client DISCOVERS the version — its reply carries the number, and
# ``vector_store.funnel_is_live`` documents a fail-safe that depends on a version-mismatched funnel
# still answering it. ``shutdown`` carries no data and opens nothing; gating it would leave an
# out-of-date operator unable to stop a daemon at all. Neither can express SQL text, a table name or
# a filter, so their exemption retains no compatibility path in ARC-064's sense.
UNVERSIONED_OPS = frozenset({"ping", "shutdown"})

SHARD_PRAGMAS = frozenset({"page_count", "freelist_count", "page_size"})
VECTOR_TABLES = {
    ("file", "float32"): "code_vector_file_f32",
    ("line", "float32"): "code_vector_line_f32",
    ("file", "float64"): "code_vector_file_f64",
    ("line", "float64"): "code_vector_line_f64",
}

# Widest wire cost of one id inside an id page: a 19-digit SQLite integer, its sign, and the
# separator that follows it. The envelope reserve covers the constant-shape response keys.
_ID_WIRE_BYTES = 21
_ID_PAGE_ENVELOPE_BYTES = 256


def id_page_rows(frame_bytes: int = MAX_LINE_BYTES) -> int:
    """Largest id page whose encoded response cannot exceed one loopback frame.

    Derived rather than picked. ``_encode_response`` REPLACES an oversized frame with the
    PAYLOAD_TOO_LARGE refusal (``orchestration/loopback_transport/client_transport.py:27-28``)
    instead of truncating it, so a page cap chosen independently of ``MAX_LINE_BYTES`` would turn
    into a denial the day either number moved.
    """
    return max(1, (frame_bytes - _ID_PAGE_ENVELOPE_BYTES) // _ID_WIRE_BYTES)


ID_PAGE_ROWS = id_page_rows()


def _deny(code: str, **details: Any) -> dict[str, Any]:
    return {"status": "DENIED", "code": code, **details}


# --- typed read surface (ARC-064) ----------------------------------------------------------------
#
# Every operation below is an exact typed read: the caller names a FACT, never a table, a column, a
# filter clause, or SQL. Each statement is a constant declared in this module with all variable data
# bound; the only assembly is choosing among this module's own clause constants and emitting a
# placeholder run from a validated list's LENGTH. Arguments are checked before the shard is touched,
# because a denial raised after the read would still have let the caller pick the query.

# The typed reads carry their own parameter-schema version, separate from FUNNEL_PROTOCOL: the
# protocol number governs the identity handshake and moves when the daemon's wire contract does,
# while this one moves when an op's ARGUMENTS change. A request that does not carry this exact
# number is denied — never served on a default, because a silent fallback is precisely the
# compatibility path ARC-064 forbids and the P-01 ruling rejects.
READ_SCHEMA_VERSION = 1


def _page_rows(row_bytes: int, frame_bytes: int = MAX_LINE_BYTES) -> int:
    """Largest page of ``row_bytes``-wide rows whose response cannot exceed one loopback frame.

    Derived rather than picked, for the reason ``id_page_rows`` states: an oversized frame is
    REPLACED with the PAYLOAD_TOO_LARGE refusal instead of truncated, so a cap chosen independently
    of ``MAX_LINE_BYTES`` becomes a denial the day either number moves.
    """
    return max(1, (frame_bytes - _ID_PAGE_ENVELOPE_BYTES) // max(1, row_bytes))


# Widest plausible encoding of one row of each shape, in bytes on the wire.
STATUS_WARNING_ROWS = _page_rows(256)
PROFILE_ROWS = _page_rows(4096)            # generator_config_json dominates a profile row
FILE_STATUS_ROWS = _page_rows(160)         # two integers, a state word, and a 64-char digest
FACT_ROWS = _page_rows(256)
CHUNK_ROWS = _page_rows(320)
CHUNK_VECTOR_ROWS = _page_rows(48 * 1024)  # a 4096-d float32 embedding is ~21.9 KB of base64
# ARC-064 bounds the REQUEST as well: an id set larger than this is refused rather than encoded into
# a frame the transport would reject, and the client batches instead.
CHUNK_ID_REQUEST_ROWS = 500

PROFILE_STATES = frozenset({"building", "ready", "active", "rollback", "retired", "failed"})
FILE_STATUS_STATES = frozenset({
    "pending", "ready", "ineligible_empty", "blocked_context", "blocked_resource", "failed",
})
VECTOR_SCOPES = frozenset({"file", "line"})
STORAGE_SUFFIX = {"float32": "f32", "float64": "f64"}
STORAGE_WIDTH = {"float32": 4, "float64": 8}
INTEGRITY_FACTS = frozenset({
    "typed_payload_shape", "file_status_shape", "payload_without_status", "capacity_projection",
})

PROFILE_COLUMNS = (
    "profile_key", "profile_id", "generator_id", "generator_revision", "dimensions",
    "storage_type", "context_policy", "distance_metric", "generator_config_json", "profile_sha256",
    "state", "expected_vector_count", "committed_vector_count", "validated_inventory_revision",
    "failure_code", "created_at", "updated_at", "validated_at", "activated_at", "retired_at",
    "payload_pruned_at", "payload_rows",
)
BUILD_CONTROL_COLUMNS = (
    "state", "file_profile_key", "line_profile_key", "fenced_inventory_revision", "lease_token",
    "started_at", "heartbeat_at", "lease_expires_at", "last_error_code", "updated_at",
)
CALIBRATION_COLUMNS = (
    "storage_layout_id", "storage_type", "dimensions", "raw_bytes_per_vector",
    "baseline_sample_vector_count", "baseline_allocated_page_bytes", "baseline_peak_transient_bytes",
    "local_sample_vector_count", "local_allocated_page_bytes", "local_peak_transient_bytes",
    "calibration_version", "last_checked",
)
WARNING_COLUMNS = (
    "code", "state", "scope", "profile_id", "expected_vector_count", "committed_vector_count",
    "required_free_bytes", "available_free_bytes", "projected_remaining_bytes", "lease_expires_at",
    "checked_at",
)
BUILD_STATUS_COLUMNS = (
    "state", "is_building", "file_profile_id", "line_profile_id", "fenced_inventory_revision",
    "expected_vector_count", "committed_vector_count", "lease_expires_at", "last_error_code",
    "updated_at",
)
FILE_STATUS_COLUMNS = ("profile_key", "file_id", "state", "source_sha256")
CHUNK_COLUMNS = ("chunk_id", "embedding_model", "dim", "created_at", "is_test")
CAPACITY_COLUMNS = (
    "storage_layout_id", "eligible_file_vector_count", "eligible_line_vector_count",
    "eligible_vector_count", "committed_target_vector_count", "remaining_vector_count",
    "effective_bytes_per_vector", "projected_persistent_bytes", "projected_remaining_payload_bytes",
    "reusable_page_bytes", "projected_filesystem_growth_bytes", "peak_transient_bytes",
    "required_free_bytes", "available_free_bytes", "projected_remaining_bytes",
)
FACT_COLUMNS = {
    "typed_payload_shape": ("profile_key", "owner_id", "profile_id", "storage_type", "dimensions",
                            "vector_bytes"),
    "file_status_shape": ("profile_key", "file_id", "state", "error"),
    "payload_without_status": ("profile_key", "file_id"),
    "capacity_projection": CAPACITY_COLUMNS,
}

_WARNING_PAGE_SQL = (
    "SELECT code,state,scope,profile_id,expected_vector_count,committed_vector_count,"
    "required_free_bytes,available_free_bytes,projected_remaining_bytes,lease_expires_at,checked_at "
    "FROM code_vector_warning_view ORDER BY "
    "CASE state WHEN 'blocked' THEN 0 ELSE 1 END,code,scope,COALESCE(profile_id,'') LIMIT ?"
)
_BUILD_STATUS_SQL = (
    "SELECT b.state,b.is_building,b.file_profile_id,b.line_profile_id,b.fenced_inventory_revision,"
    "b.expected_vector_count,b.committed_vector_count,b.lease_expires_at,b.last_error_code,"
    "b.updated_at,m.last_applied_inventory_revision "
    "FROM code_vector_build_status_view AS b "
    "LEFT JOIN code_vector_maintenance_state AS m ON m.state_id=1"
)
_BUILD_CONTROL_SQL = (
    "SELECT " + ",".join(BUILD_CONTROL_COLUMNS) +
    " FROM code_vector_build_control WHERE control_id=1"
)
_WATERMARK_SQL = (
    "SELECT last_applied_inventory_revision FROM code_vector_maintenance_state WHERE state_id=1"
)
_CALIBRATION_SQL = (
    "SELECT " + ",".join(CALIBRATION_COLUMNS) +
    " FROM code_vector_storage_calibration WHERE storage_layout_id=?"
)
# The payload count rides the profile row as a correlated subquery rather than a statement per
# profile: the sites this replaces issued one COUNT round trip per profile inside a loop, and the
# N+1 they paid on the wire becomes zero extra statements here.
_PROFILE_PAGE_SQL = {
    scope: (
        "SELECT " + ",".join(PROFILE_COLUMNS[:-1]) + ",CASE p.storage_type"
        f" WHEN 'float32' THEN (SELECT COUNT(*) FROM code_vector_{scope}_f32 v"
        " WHERE v.profile_key=p.profile_key)"
        f" WHEN 'float64' THEN (SELECT COUNT(*) FROM code_vector_{scope}_f64 v"
        " WHERE v.profile_key=p.profile_key)"
        f" ELSE 0 END FROM code_vector_{scope}_profiles p"
    )
    for scope in ("file", "line")
}
_NEXT_PROFILE_KEY_SQL = {
    scope: f"SELECT COALESCE(MAX(profile_key),0)+1 FROM code_vector_{scope}_profiles"
    for scope in ("file", "line")
}
_PROFILE_FILTER_SQL = {
    "profile_key": "p.profile_key=?",
    "profile_id": "p.profile_id=?",
    "state": "p.state=?",
}
_FILE_STATUS_PAGE_SQL = (
    "SELECT " + ",".join(FILE_STATUS_COLUMNS) + " FROM code_vector_file_status"
)
_FILE_STATUS_CURSOR_SQL = "(profile_key>? OR (profile_key=? AND file_id>?))"
_FILE_STATUS_ORDER_SQL = " ORDER BY profile_key,file_id LIMIT ?"
_FACT_TYPED_PAYLOAD_SQL = {
    (scope, storage): (
        f"SELECT v.profile_key,v.{'file_id' if scope == 'file' else 'line_id'},p.profile_id,"
        "p.storage_type,p.dimensions,length(v.vector) "
        f"FROM code_vector_{scope}_{suffix} v "
        f"JOIN code_vector_{scope}_profiles p ON p.profile_key=v.profile_key "
        "WHERE (p.storage_type<>? OR length(v.vector)<>p.dimensions*?)"
    )
    for scope in ("file", "line")
    for storage, suffix in STORAGE_SUFFIX.items()
}
_FACT_TYPED_PAYLOAD_ORDER = {
    scope: f" ORDER BY v.profile_key,v.{'file_id' if scope == 'file' else 'line_id'} LIMIT ?"
    for scope in ("file", "line")
}
_FACT_TYPED_PAYLOAD_CURSOR = {
    scope: (f"(v.profile_key>? OR (v.profile_key=? AND "
            f"v.{'file_id' if scope == 'file' else 'line_id'}>?))")
    for scope in ("file", "line")
}
# The K1 file-status leg, unchanged from the JOIN it replaces except for its keyset and its bound.
# The CASE and the WHERE state the same three conditions, so a row is reported once with the first
# condition it meets — dropping either half would change which violations are counted.
_FACT_FILE_STATUS_SQL = (
    "SELECT s.profile_key,s.file_id,s.state,"
    "CASE WHEN p.profile_key IS NULL THEN 'profile' "
    "WHEN s.state='ready' AND ((p.storage_type='float32' AND v32.file_id IS NULL) "
    "OR (p.storage_type='float64' AND v64.file_id IS NULL) "
    "OR p.storage_type NOT IN ('float32','float64')) THEN 'ready_without_payload' "
    "WHEN s.state<>'ready' AND (v32.file_id IS NOT NULL OR v64.file_id IS NOT NULL) "
    "THEN 'payload_for_nonready' END "
    "FROM code_vector_file_status s "
    "LEFT JOIN code_vector_file_profiles p ON p.profile_key=s.profile_key "
    "LEFT JOIN code_vector_file_f32 v32 ON v32.profile_key=s.profile_key AND v32.file_id=s.file_id "
    "LEFT JOIN code_vector_file_f64 v64 ON v64.profile_key=s.profile_key AND v64.file_id=s.file_id "
    "WHERE (p.profile_key IS NULL "
    "OR (s.state='ready' AND ((p.storage_type='float32' AND v32.file_id IS NULL) "
    "OR (p.storage_type='float64' AND v64.file_id IS NULL) "
    "OR p.storage_type NOT IN ('float32','float64'))) "
    "OR (s.state<>'ready' AND (v32.file_id IS NOT NULL OR v64.file_id IS NOT NULL)))"
)
_FACT_FILE_STATUS_CURSOR = "(s.profile_key>? OR (s.profile_key=? AND s.file_id>?))"
_FACT_FILE_STATUS_ORDER = " ORDER BY s.profile_key,s.file_id LIMIT ?"
_FACT_PAYLOAD_WITHOUT_STATUS_SQL = {
    storage: (
        f"SELECT v.profile_key,v.file_id FROM code_vector_file_{suffix} v "
        "LEFT JOIN code_vector_file_status s "
        "ON s.profile_key=v.profile_key AND s.file_id=v.file_id WHERE s.file_id IS NULL"
    )
    for storage, suffix in STORAGE_SUFFIX.items()
}
_FACT_PAYLOAD_WITHOUT_STATUS_CURSOR = "(v.profile_key>? OR (v.profile_key=? AND v.file_id>?))"
_FACT_PAYLOAD_WITHOUT_STATUS_ORDER = " ORDER BY v.profile_key,v.file_id LIMIT ?"
_FACT_CAPACITY_SQL = (
    "SELECT " + ",".join(CAPACITY_COLUMNS) + " FROM code_vector_capacity_projection"
)
_FACT_CAPACITY_CURSOR = "storage_layout_id>?"
_FACT_CAPACITY_ORDER = " ORDER BY storage_layout_id LIMIT ?"
# One native-cosine self-distance sample per profile: the promotion smoke test. It is a typed read
# rather than a statement because a vector function is exactly what must not travel as SQL text —
# the caller names a profile and gets a number back, and the tolerance stays its own decision.
_SELF_SMOKE_SQL = {
    (scope, storage): (
        f"SELECT {'file_id' if scope == 'file' else 'line_id'},vector_distance_cos(vector,vector) "
        f"FROM code_vector_{scope}_{suffix} WHERE profile_key=? LIMIT 1"
    )
    for scope in ("file", "line")
    for storage, suffix in STORAGE_SUFFIX.items()
}
_CHUNK_PAGE_SQL = {
    False: "SELECT " + ",".join(CHUNK_COLUMNS) + " FROM chunk_embeddings",
    True: "SELECT " + ",".join((*CHUNK_COLUMNS, "embedding")) + " FROM chunk_embeddings",
}
_CHUNK_MODEL_ORDER = " ORDER BY chunk_id LIMIT ?"
_CHUNK_ALL_ORDER = " ORDER BY embedding_model,chunk_id LIMIT ?"


def _read_field(name: str, expected: str, received: Any) -> KaizenDenied:
    """The one denial every typed read raises for a malformed or out-of-vocabulary argument."""
    return KaizenDenied(
        "DENIED_VECTOR_READ_FIELD",
        {"field": name, "expected": expected, "received": str(received)[:120]},
        exit_code=2,
    )


def _require_read_schema(args: dict[str, Any]) -> None:
    """Refuse any typed read whose parameter schema is not exactly this funnel's (ARC-064, P-01).

    ``True`` equals ``1`` in Python, so the version is type-checked as well as compared: a bare
    truthy field must never authenticate the schema.
    """
    version = args.get("schema")
    if isinstance(version, bool) or not isinstance(version, int) or version != READ_SCHEMA_VERSION:
        raise KaizenDenied(
            "DENIED_VECTOR_READ_SCHEMA",
            {"expected_schema": READ_SCHEMA_VERSION, "received_schema": version,
             "required_action": "upgrade the client to this engine's typed vector read schema"},
            exit_code=2,
        )


def _read_int(args: dict[str, Any], name: str, *, default: int | None = None,
              required: bool = False) -> int | None:
    value = args.get(name)
    if value is None:
        if required:
            raise _read_field(name, "integer", None)
        return default
    if isinstance(value, bool) or not isinstance(value, int):
        raise _read_field(name, "integer", value)
    return value


def _read_text(args: dict[str, Any], name: str, *, allowed: frozenset[str] | None = None,
               required: bool = False) -> str | None:
    value = args.get(name)
    if value is None:
        if required:
            raise _read_field(name, "text", None)
        return None
    if not isinstance(value, str):
        raise _read_field(name, "text", value)
    if allowed is not None and value not in allowed:
        raise _read_field(name, "one of " + ",".join(sorted(allowed)), value)
    return value


def _read_flag(args: dict[str, Any], name: str) -> bool:
    value = args.get(name)
    if value is None:
        return False
    if not isinstance(value, bool):
        raise _read_field(name, "boolean", value)
    return value


def _read_limit(args: dict[str, Any], cap: int) -> int:
    """A caller may ask for FEWER rows; the frame-derived cap is the funnel's and cannot be raised."""
    requested = _read_int(args, "limit", default=cap)
    return max(1, min(int(requested or cap), cap))


def _read_cursor(args: dict[str, Any], shape: tuple[str, ...]) -> tuple[Any, ...] | None:
    """A keyset cursor as a list of exactly the key columns, each of its declared type."""
    value = args.get("after")
    if value is None:
        return None
    if not isinstance(value, (list, tuple)) or len(value) != len(shape):
        raise _read_field("after", f"list of {len(shape)} ({','.join(shape)})", value)
    resolved: list[Any] = []
    for kind, element in zip(shape, value):
        if kind == "int":
            if isinstance(element, bool) or not isinstance(element, int):
                raise _read_field("after", "integer key", element)
        elif not isinstance(element, str):
            raise _read_field("after", "text key", element)
        resolved.append(element)
    return tuple(resolved)


def _read_text_set(args: dict[str, Any], name: str, allowed: frozenset[str], *,
                   cap: int) -> tuple[str, ...] | None:
    value = args.get(name)
    if value is None:
        return None
    if not isinstance(value, (list, tuple)) or not value:
        raise _read_field(name, "non-empty list", value)
    if len(value) > cap:
        raise _read_field(name, f"at most {cap} entries", len(value))
    for element in value:
        if not isinstance(element, str) or element not in allowed:
            raise _read_field(name, "one of " + ",".join(sorted(allowed)), element)
    return tuple(value)


def _read_id_set(args: dict[str, Any], name: str, *, cap: int) -> tuple[str, ...]:
    value = args.get(name)
    if not isinstance(value, (list, tuple)) or not value:
        raise _read_field(name, "non-empty list of ids", value)
    if len(value) > cap:
        raise _read_field(name, f"at most {cap} ids", len(value))
    for element in value:
        if not isinstance(element, str):
            raise _read_field(name, "text id", element)
    return tuple(value)


def _wire(value: Any) -> Any:
    """Tag a blob for the wire exactly as the generic ops do, so clients decode one way."""
    return ("b64lob:" + encode_blob(value)) if isinstance(value, (bytes, bytearray)) else value


# --- typed mutation surface (ARC-064) ------------------------------------------------------------
#
# The write half of the typed surface. Each operation below is exact: the caller names WHAT IT IS
# DOING and hands over typed fields, and this module owns every statement, every identifier, and the
# transaction boundary. A PRECONDITION is a typed field too — an expected control state, an expected
# profile hash, an expected watermark, an expected free profile key — and the funnel builds the
# SELECT that tests it from its own constants and runs it inside the same BEGIN IMMEDIATE that
# carries the writes it authorizes. That is the compound read-check-write ARC-064's third sentence
# requires, obtained without the caller-supplied SELECT text its first two sentences forbid.
#
# The batches these replace carried their preconditions as client SQL (``vector_store.assertion``).
# That shape satisfied the third sentence while violating the first two, so it is precisely the
# compatibility path ARC-064 says must not be retained.

# Moves when a mutation op's ARGUMENTS change, independently of ``READ_SCHEMA_VERSION`` and of
# ``FUNNEL_PROTOCOL``. A request that does not carry this exact number is denied, never served on a
# default: a silent fallback is the compatibility path ARC-064 forbids and the P-01 ruling rejects.
MUTATION_SCHEMA_VERSION = 1

# Request bounds (ARC-064 caps the request as well as the response). Each restates a bound the
# caller already had, in the one place that can enforce it.
COMMIT_ROW_LIMIT = 64          # ``vector_update`` refuses ``--batch-size`` above 64
DELETE_ID_LIMIT = 500          # one bounded id chunk per typed delete
PROFILE_UPDATE_LIMIT = 128     # profiles are a handful per scope, never a corpus-scale set
EVIDENCE_NAME_LIMIT = 500
MAX_VECTOR_DIMENSIONS = 8192   # above the 4096 the shipped layout stores, below any frame concern

BUILD_CONTROL_STATES = frozenset({
    "idle", "building", "validating", "awaiting_promotion", "promoting", "smoke_testing",
    "cleaning", "rolling_back", "interrupted", "failed",
})
# The build states an inventory change may knock a build out of. Declared once here and rendered
# into the two statements that name it, so the shard schema's vocabulary has exactly one copy.
INTERRUPTIBLE_STATES = (
    "building", "validating", "awaiting_promotion", "promoting", "smoke_testing", "cleaning",
    "rolling_back",
)
_INTERRUPTIBLE_LIST = ",".join(f"'{state}'" for state in INTERRUPTIBLE_STATES)
BUILD_TRANSITIONS = frozenset({"interrupted", "failed", "cleaning"})
PROFILE_VALIDATE_MODES = frozenset({"active", "candidate"})
PROMOTE_MODES = frozenset({"activate", "restore", "cleanup"})
CONVERGE_DELETES = frozenset({"line_payload", "file_payload", "file_status", "stray_file_payload"})

# Field schemas for the two wide row shapes. Declaring them as (name, kind) pairs is what makes the
# parameter schema versionable: the op validates exactly these names in exactly this order and binds
# them into a statement whose column list is the same tuple.
_PROJECTION_FIELDS = (
    ("storage_layout_id", "text"), ("file_profile_key", "int?"), ("line_profile_key", "int?"),
    ("inventory_revision", "int"), ("projection_sha256", "text"), ("audited_file_count", "int"),
    ("eligible_file_vector_count", "int"), ("eligible_line_vector_count", "int"),
    ("eligible_vector_count", "int"), ("committed_target_vector_count", "int"),
    ("remaining_vector_count", "int"), ("effective_bytes_per_vector", "int"),
    ("projected_persistent_bytes", "int"), ("projected_remaining_payload_bytes", "int"),
    ("reusable_page_bytes", "int"), ("projected_filesystem_growth_bytes", "int"),
    ("peak_transient_bytes", "int"), ("required_free_bytes", "int"),
    ("available_free_bytes", "int"), ("projected_remaining_bytes", "int"),
    ("calculation_source", "text"), ("state", "text"), ("approval_kind", "text?"),
    ("confirmed_projection_sha256", "text?"), ("confirmed_at", "text?"), ("last_checked", "text"),
)
_CALIBRATION_FIELDS = (
    ("storage_layout_id", "text"), ("storage_type", "text"), ("dimensions", "int"),
    ("raw_bytes_per_vector", "int"), ("baseline_sample_vector_count", "int"),
    ("baseline_allocated_page_bytes", "int"), ("baseline_peak_transient_bytes", "int"),
    ("calibration_version", "int"), ("last_checked", "text"),
)
_NEW_PROFILE_FIELDS = (
    ("generator_id", "text"), ("generator_revision", "text"), ("dimensions", "int"),
    ("storage_type", "text"), ("context_policy", "text"), ("distance_metric", "text"),
    ("generator_config_json", "text"),
)

_OWNER_COLUMN = {"file": "file_id", "line": "line_id"}

_MUT_BUILD_FENCE_SQL = (
    "SELECT 1 FROM code_vector_build_control WHERE control_id=1 AND state='building' "
    "AND fenced_inventory_revision=? AND lease_token=?"
)
_MUT_CONTROL_STATE_SQL = "SELECT 1 FROM code_vector_build_control WHERE control_id=1 AND state=?"
_MUT_CONTROL_PRESENT_SQL = "SELECT 1 FROM code_vector_build_control WHERE control_id=1"
_MUT_PAYLOAD_UPSERT_SQL = {
    scope: (f"INSERT OR REPLACE INTO code_vector_{scope}_f32 "
            f"(profile_key,{_OWNER_COLUMN[scope]},vector) VALUES (?,?,vector32(?))")
    for scope in ("file", "line")
}
_MUT_COMMITTED_SQL = {
    scope: (f"UPDATE code_vector_{scope}_profiles SET committed_vector_count="
            f"(SELECT COUNT(*) FROM code_vector_{scope}_f32 WHERE profile_key=?),updated_at=? "
            "WHERE profile_key=?")
    for scope in ("file", "line")
}
# The rollback leg deliberately does NOT stamp ``updated_at``: it is undoing a write, and the
# statement it replaces did not stamp it either.
_MUT_COMMITTED_BARE_SQL = {
    scope: (f"UPDATE code_vector_{scope}_profiles SET committed_vector_count="
            f"(SELECT COUNT(*) FROM code_vector_{scope}_f32 WHERE profile_key=?) WHERE profile_key=?")
    for scope in ("file", "line")
}
_MUT_FILE_STATUS_SQL = (
    "INSERT OR REPLACE INTO code_vector_file_status "
    "(profile_key,file_id,source_sha256,token_count,context_limit,state,reason_code,last_checked) "
    "VALUES (?,?,?,?,?,?,?,?)"
)
_MUT_HEARTBEAT_SQL = (
    "UPDATE code_vector_build_control SET heartbeat_at=?,lease_expires_at=?,updated_at=? "
    "WHERE control_id=1"
)
_MUT_INTERRUPT_SQL = (
    "UPDATE code_vector_build_control SET state='interrupted',lease_token=NULL,heartbeat_at=NULL,"
    "lease_expires_at=NULL,last_error_code=?,updated_at=? WHERE control_id=1"
)
_MUT_FAILED_SQL = (
    "UPDATE code_vector_build_control SET state='failed',lease_token=NULL,heartbeat_at=NULL,"
    "lease_expires_at=NULL,last_error_code=?,updated_at=? WHERE control_id=1"
)
_MUT_IDLE_SQL = (
    "UPDATE code_vector_build_control SET state='idle',file_profile_key=NULL,line_profile_key=NULL,"
    "fenced_inventory_revision=NULL,lease_token=NULL,started_at=NULL,heartbeat_at=NULL,"
    "lease_expires_at=NULL,last_error_code=NULL,updated_at=? WHERE control_id=1"
)
_MUT_CLEANING_SQL = (
    "UPDATE code_vector_build_control SET state='cleaning',heartbeat_at=?,updated_at=? "
    "WHERE control_id=1 AND state='smoke_testing'"
)
_MUT_SMOKE_SQL = (
    "UPDATE code_vector_build_control SET state='smoke_testing',heartbeat_at=?,updated_at=? "
    "WHERE control_id=1"
)
_MUT_AWAITING_SQL = (
    "UPDATE code_vector_build_control SET state='awaiting_promotion',heartbeat_at=?,"
    "lease_expires_at=?,updated_at=? WHERE control_id=1"
)
_MUT_BUILD_CONTROL_CLAIM_SQL = (
    "INSERT OR REPLACE INTO code_vector_build_control "
    "(control_id,state,file_profile_key,line_profile_key,fenced_inventory_revision,lease_token,"
    "started_at,heartbeat_at,lease_expires_at,last_error_code,updated_at) "
    "VALUES (1,'building',?,?,?,?,?,?,?,NULL,?)"
)
# Each candidate profile is selected by the correlated subquery rather than by a key the caller
# read beforehand, so the whole failure lands as one transaction with nothing to re-assert: an
# already-active profile is excluded by the same statement that would have updated it.
_MUT_FAIL_CANDIDATE_SQL = {
    scope: (f"UPDATE code_vector_{scope}_profiles SET state='failed',failure_code=?,updated_at=? "
            f"WHERE profile_key=(SELECT {scope}_profile_key FROM code_vector_build_control "
            "WHERE control_id=1) AND state<>'active'")
    for scope in ("file", "line")
}
_MUT_PROFILE_STATE_SQL = {
    scope: f"SELECT 1 FROM code_vector_{scope}_profiles WHERE profile_key=? AND state=?"
    for scope in ("file", "line")
}
_MUT_PROFILE_HASH_SQL = {
    scope: (f"SELECT 1 FROM code_vector_{scope}_profiles WHERE profile_key=? AND profile_id=? "
            "AND profile_sha256=? AND state=?")
    for scope in ("file", "line")
}
_MUT_PROFILE_KEY_FREE_SQL = {
    scope: f"SELECT 1 FROM code_vector_{scope}_profiles WHERE profile_key=? OR profile_id=?"
    for scope in ("file", "line")
}
_MUT_PROFILE_STATE_ABSENT_SQL = {
    scope: f"SELECT 1 FROM code_vector_{scope}_profiles WHERE state=?"
    for scope in ("file", "line")
}
_MUT_PROFILE_COVERAGE_SQL = {
    scope: (f"SELECT 1 FROM code_vector_{scope}_profiles WHERE profile_key=? AND state='active' "
            f"AND expected_vector_count=(SELECT COUNT(*) FROM code_vector_{scope}_f32 "
            "WHERE profile_key=?)")
    for scope in ("file", "line")
}
_MUT_PROFILE_CANDIDATE_SQL = {
    scope: (f"SELECT 1 FROM code_vector_{scope}_profiles WHERE profile_key=? AND profile_sha256=? "
            f"AND expected_vector_count=(SELECT COUNT(*) FROM code_vector_{scope}_f32 "
            "WHERE profile_key=?)")
    for scope in ("file", "line")
}
_MUT_PROFILE_VALIDATED_SQL = {
    scope: (f"UPDATE code_vector_{scope}_profiles SET committed_vector_count="
            f"(SELECT COUNT(*) FROM code_vector_{scope}_f32 WHERE profile_key=?),"
            "validated_inventory_revision=?,validated_at=?,updated_at=? WHERE profile_key=?")
    for scope in ("file", "line")
}
_MUT_PROFILE_READY_SQL = {
    scope: (f"UPDATE code_vector_{scope}_profiles SET state='ready',committed_vector_count="
            f"(SELECT COUNT(*) FROM code_vector_{scope}_f32 WHERE profile_key=?),"
            "validated_inventory_revision=?,validated_at=?,updated_at=? WHERE profile_key=?")
    for scope in ("file", "line")
}
_MUT_PROFILE_INSERT_SQL = {
    scope: (f"INSERT INTO code_vector_{scope}_profiles (profile_key,profile_id,"
            + ",".join(name for name, _kind in _NEW_PROFILE_FIELDS) +
            ",profile_sha256,state,expected_vector_count,committed_vector_count,created_at,"
            "updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,'building',0,0,?,?)")
    for scope in ("file", "line")
}
_MUT_PROFILE_UNFAIL_SQL = {
    scope: (f"UPDATE code_vector_{scope}_profiles SET state='building',failure_code=NULL,"
            "updated_at=? WHERE profile_key=?")
    for scope in ("file", "line")
}
_MUT_PROFILE_EXPECTED_SQL = {
    scope: (f"UPDATE code_vector_{scope}_profiles SET expected_vector_count=?,updated_at=? "
            "WHERE profile_key=?")
    for scope in ("file", "line")
}
_MUT_FILE_EXPECTED_FROM_STATUS_SQL = (
    "UPDATE code_vector_file_profiles SET expected_vector_count="
    "(SELECT COUNT(*) FROM code_vector_file_status WHERE profile_key=? AND state='ready'),"
    "updated_at=? WHERE profile_key=?"
)
_MUT_PROFILE_COUNTS_SQL = {
    scope: (f"UPDATE code_vector_{scope}_profiles SET committed_vector_count=?,updated_at=? "
            "WHERE profile_key=?")
    for scope in ("file", "line")
}
_MUT_PROFILE_BOTH_COUNTS_SQL = {
    scope: (f"UPDATE code_vector_{scope}_profiles SET expected_vector_count=?,"
            "committed_vector_count=?,updated_at=? WHERE profile_key=?")
    for scope in ("file", "line")
}
_MUT_DEMOTE_SQL = {
    scope: (f"UPDATE code_vector_{scope}_profiles SET state='rollback',updated_at=? "
            "WHERE profile_key=?")
    for scope in ("file", "line")
}
_MUT_ACTIVATE_SQL = {
    scope: (f"UPDATE code_vector_{scope}_profiles SET state='active',activated_at=?,updated_at=? "
            "WHERE profile_key=?")
    for scope in ("file", "line")
}
_MUT_RESTORE_ACTIVE_SQL = {
    scope: (f"UPDATE code_vector_{scope}_profiles SET state='active',retired_at=NULL,updated_at=? "
            "WHERE profile_key=?")
    for scope in ("file", "line")
}
_MUT_SMOKE_FAILED_SQL = {
    scope: (f"UPDATE code_vector_{scope}_profiles SET state='failed',failure_code=?,"
            "activated_at=NULL,updated_at=? WHERE profile_key=?")
    for scope in ("file", "line")
}
_MUT_RETIRE_SQL = {
    scope: (f"UPDATE code_vector_{scope}_profiles SET state='retired',committed_vector_count=0,"
            "retired_at=?,payload_pruned_at=?,updated_at=? WHERE profile_key=?")
    for scope in ("file", "line")
}
_MUT_PRUNE_PAYLOAD_SQL = {
    scope: f"DELETE FROM code_vector_{scope}_f32 WHERE profile_key=?"
    for scope in ("file", "line")
}
_MUT_PRUNE_STATUS_SQL = "DELETE FROM code_vector_file_status WHERE profile_key=?"
_MUT_CALIBRATION_SQL = (
    "INSERT OR REPLACE INTO code_vector_storage_calibration "
    "(storage_layout_id,storage_type,dimensions,raw_bytes_per_vector,baseline_sample_vector_count,"
    "baseline_allocated_page_bytes,baseline_peak_transient_bytes,local_sample_vector_count,"
    "local_allocated_page_bytes,local_peak_transient_bytes,calibration_version,last_checked) "
    "VALUES (?,?,?,?,?,?,?,COALESCE((SELECT local_sample_vector_count FROM "
    "code_vector_storage_calibration WHERE storage_layout_id=?),0),"
    "COALESCE((SELECT local_allocated_page_bytes FROM code_vector_storage_calibration "
    "WHERE storage_layout_id=?),0),COALESCE((SELECT local_peak_transient_bytes FROM "
    "code_vector_storage_calibration WHERE storage_layout_id=?),0),?,?)"
)
_MUT_CALIBRATION_SAMPLE_SQL = (
    "UPDATE code_vector_storage_calibration SET "
    "local_sample_vector_count=local_sample_vector_count+?,"
    "local_allocated_page_bytes=local_allocated_page_bytes+?,last_checked=? "
    "WHERE storage_layout_id=?"
)
_MUT_PROJECTION_SQL = (
    "INSERT OR REPLACE INTO code_vector_capacity_projection ("
    + ",".join(name for name, _kind in _PROJECTION_FIELDS) + ") VALUES ("
    + ",".join("?" for _f in _PROJECTION_FIELDS) + ")"
)
# ``{run}`` is filled with a placeholder run built from a VALIDATED list's LENGTH — never from its
# data — which is the same discipline the typed reads apply (``_file_status_page``).
_MUT_DELETE_BY_OWNER_SQL = {
    scope: (f"DELETE FROM code_vector_{scope}_f32 "
            f"WHERE profile_key=? AND {_OWNER_COLUMN[scope]} IN ({{run}})")
    for scope in ("file", "line")
}
_MUT_DELETE_STATUS_BY_FILE_SQL = (
    "DELETE FROM code_vector_file_status WHERE profile_key=? AND file_id IN ({run})"
)
_MUT_SWEEP_DELETE_SQL = {
    ("line_payload", "float32"): "DELETE FROM code_vector_line_f32 WHERE line_id IN ({run})",
    ("line_payload", "float64"): "DELETE FROM code_vector_line_f64 WHERE line_id IN ({run})",
    ("file_payload", "float32"): "DELETE FROM code_vector_file_f32 WHERE file_id IN ({run})",
    ("file_payload", "float64"): "DELETE FROM code_vector_file_f64 WHERE file_id IN ({run})",
    ("file_status", None): "DELETE FROM code_vector_file_status WHERE file_id IN ({run})",
}
# Payload rows with no status row, kept per ``(profile_key, file_id)``: ``integrity.py`` reports this
# leg per profile, so a file-id-level repair would leave a violation the scanner keeps raising.
_MUT_STRAY_PAYLOAD_SQL = {
    storage: (f"DELETE FROM code_vector_file_{suffix} WHERE file_id IN ({{run}}) AND NOT EXISTS "
              f"(SELECT 1 FROM code_vector_file_status s "
              f"WHERE s.profile_key=code_vector_file_{suffix}.profile_key "
              f"AND s.file_id=code_vector_file_{suffix}.file_id)")
    for storage, suffix in STORAGE_SUFFIX.items()
}
_MUT_MAINTENANCE_INTERRUPT_SQL = (
    "UPDATE code_vector_build_control SET state='interrupted',lease_token=NULL,heartbeat_at=NULL,"
    "lease_expires_at=NULL,last_error_code='INVENTORY_CHANGED',updated_at=? "
    f"WHERE control_id=1 AND state IN ({_INTERRUPTIBLE_LIST})"
)
_MUT_FENCED_INTERRUPT_SQL = (
    "UPDATE code_vector_build_control SET state='interrupted',lease_token=NULL,heartbeat_at=NULL,"
    "lease_expires_at=NULL,last_error_code='INVENTORY_CHANGED',updated_at=? "
    "WHERE control_id=1 AND fenced_inventory_revision IS NOT NULL "
    f"AND fenced_inventory_revision<>? AND state IN ({_INTERRUPTIBLE_LIST})"
)
# The ``committed_vector_count>`` guard is load-bearing, not a shortcut: the profile table carries
# ``CHECK (committed_vector_count <= expected_vector_count)``, so an unguarded re-derivation would
# ABORT the batch for any profile already holding more payload rows than its expectation.
_MUT_COMMITTED_RESYNC_SQL = tuple(
    ((f"UPDATE code_vector_{scope}_profiles SET committed_vector_count="
      f"(SELECT COUNT(*) FROM code_vector_{scope}_{suffix} "
      f"WHERE profile_key=code_vector_{scope}_profiles.profile_key),updated_at=? "
      "WHERE storage_type=? AND committed_vector_count>"
      f"(SELECT COUNT(*) FROM code_vector_{scope}_{suffix} "
      f"WHERE profile_key=code_vector_{scope}_profiles.profile_key)"), storage)
    for scope in ("file", "line")
    for suffix, storage in (("f32", "float32"), ("f64", "float64"))
)
_MUT_WATERMARK_UNMOVED_SQL = (
    "SELECT 1 FROM code_vector_maintenance_state "
    "WHERE state_id=1 AND last_applied_inventory_revision=?"
)
_MUT_WATERMARK_ADVANCE_SQL = (
    "UPDATE code_vector_maintenance_state SET last_applied_inventory_revision=?,updated_at=? "
    "WHERE state_id=1"
)
_MUT_EVIDENCE_MODEL_DELETE_SQL = "DELETE FROM chunk_embeddings WHERE embedding_model=?"
_MUT_EVIDENCE_CHUNK_DELETE_SQL = "DELETE FROM chunk_embeddings WHERE chunk_id IN ({run})"


def _require_mutation_schema(args: dict[str, Any]) -> None:
    """Refuse any typed mutation whose parameter schema is not exactly this funnel's (ARC-064, P-01).

    ``True`` equals ``1`` in Python, so the version is type-checked as well as compared.
    """
    version = args.get("schema")
    if (isinstance(version, bool) or not isinstance(version, int)
            or version != MUTATION_SCHEMA_VERSION):
        raise KaizenDenied(
            "DENIED_VECTOR_MUTATION_SCHEMA",
            {"expected_schema": MUTATION_SCHEMA_VERSION, "received_schema": version,
             "required_action": "upgrade the client to this engine's typed vector mutation schema"},
            exit_code=2,
        )


def _precondition(name: str, **facts: Any) -> KaizenDenied:
    """The one denial a typed mutation raises when its in-transaction precondition does not hold.

    Raised INSIDE the transaction so the surrounding ROLLBACK fires and nothing survives. The caller
    remaps this to its own operator-facing vocabulary (``code_vectors/profiles._guarded``): the
    operator must see "the build state moved", never a transport code.
    """
    return KaizenDenied(
        "DENIED_VECTOR_PRECONDITION",
        {"precondition": name,
         **{key: value for key, value in facts.items() if value is not None},
         "required_action": "the shard state moved after it was read; rerun the operation"},
        exit_code=2,
    )


class _Fields:
    """Typed-field reader for one mutation request; every malformed field is one denial code.

    Validation runs BEFORE the shard is touched, for the reason the typed reads state: a denial
    raised after the write would still have let the caller pick what happened.
    """

    def __init__(self, args: dict[str, Any], where: str = "") -> None:
        self._args = args
        self._where = where

    def deny(self, name: str, expected: str, received: Any) -> KaizenDenied:
        return KaizenDenied(
            "DENIED_VECTOR_MUTATION_FIELD",
            {"field": f"{self._where}{name}", "expected": expected,
             "received": str(received)[:120]},
            exit_code=2,
        )

    def integer(self, name: str, *, minimum: int | None = None) -> int:
        value = self._args.get(name)
        if isinstance(value, bool) or not isinstance(value, int):
            raise self.deny(name, "integer", value)
        if minimum is not None and value < minimum:
            raise self.deny(name, f"integer >= {minimum}", value)
        return value

    def optional_integer(self, name: str, *, minimum: int | None = None) -> int | None:
        return None if self._args.get(name) is None else self.integer(name, minimum=minimum)

    def text(self, name: str, *, allowed: frozenset[str] | None = None,
             max_length: int = 4096) -> str:
        value = self._args.get(name)
        if not isinstance(value, str):
            raise self.deny(name, "text", value)
        if len(value) > max_length:
            raise self.deny(name, f"text of at most {max_length} characters", len(value))
        if allowed is not None and value not in allowed:
            raise self.deny(name, "one of " + ",".join(sorted(allowed)), value)
        return value

    def optional_text(self, name: str, *, allowed: frozenset[str] | None = None,
                      max_length: int = 4096) -> str | None:
        if self._args.get(name) is None:
            return None
        return self.text(name, allowed=allowed, max_length=max_length)

    def flag(self, name: str) -> bool:
        value = self._args.get(name)
        if value is None:
            return False
        if not isinstance(value, bool):
            raise self.deny(name, "boolean", value)
        return value

    def id_list(self, name: str, *, cap: int = DELETE_ID_LIMIT,
                allow_empty: bool = False) -> list[int]:
        value = self._args.get(name)
        if value is None and allow_empty:
            return []
        if not isinstance(value, (list, tuple)) or (not value and not allow_empty):
            raise self.deny(name, "non-empty list of integer ids", value)
        if len(value) > cap:
            raise self.deny(name, f"at most {cap} ids", len(value))
        for element in value:
            if isinstance(element, bool) or not isinstance(element, int):
                raise self.deny(name, "integer id", element)
        return list(value)

    def text_list(self, name: str, *, cap: int, max_length: int = 4096) -> list[str]:
        value = self._args.get(name)
        if not isinstance(value, (list, tuple)) or not value:
            raise self.deny(name, "non-empty list of text", value)
        if len(value) > cap:
            raise self.deny(name, f"at most {cap} entries", len(value))
        for element in value:
            if not isinstance(element, str) or len(element) > max_length:
                raise self.deny(name, "text", element)
        return list(value)

    def numbers(self, name: str, *, cap: int) -> list[float]:
        value = self._args.get(name)
        if not isinstance(value, (list, tuple)) or not value:
            raise self.deny(name, "non-empty list of numbers", value)
        if len(value) > cap:
            raise self.deny(name, f"at most {cap} components", len(value))
        for element in value:
            if isinstance(element, bool) or not isinstance(element, (int, float)):
                raise self.deny(name, "number", element)
        return list(value)

    def entries(self, name: str, *, cap: int, allow_empty: bool = False) -> list[dict[str, Any]]:
        value = self._args.get(name)
        if value is None and allow_empty:
            return []
        if not isinstance(value, (list, tuple)) or (not value and not allow_empty):
            raise self.deny(name, "non-empty list of objects", value)
        if len(value) > cap:
            raise self.deny(name, f"at most {cap} entries", len(value))
        for element in value:
            if not isinstance(element, dict):
                raise self.deny(name, "object", element)
        return list(value)

    def row(self, name: str, schema: tuple[tuple[str, str], ...]) -> list[Any]:
        """One declared row shape, validated field by field and returned in the schema's order."""
        value = self._args.get(name)
        if not isinstance(value, dict):
            raise self.deny(name, "object", value)
        reader = _Fields(value, f"{self._where}{name}.")
        bound: list[Any] = []
        for field, kind in schema:
            if kind == "int":
                bound.append(reader.integer(field))
            elif kind == "int?":
                bound.append(reader.optional_integer(field))
            elif kind == "text":
                bound.append(reader.text(field))
            else:
                bound.append(reader.optional_text(field))
        return bound


def _placeholders(values: list[Any]) -> str:
    """A placeholder run built from a VALIDATED list's LENGTH, never from its data."""
    return ",".join("?" for _value in values)


# --- shard file lifecycle (ARC-054 cutover, ARC-064 typing) --------------------------------------
#
# ``vector/snapshot`` and ``vector/swap`` are the two operations whose caller-supplied identifier is
# a FILE name rather than a row, and they survive the typed-surface end state because ARC-054 gives
# the funnel — and only the funnel — the swap. They are bounded and validated here, once, for both.
#
# The name never reaches SQL. pyturso 0.6.1 parses ``VACUUM INTO`` only with a string literal
# (``VACUUM INTO ?`` is ``Parse error: VACUUM INTO requires a string literal path``), so a bound
# parameter is not available; ``_snapshot`` instead VACUUMs to a name the FUNNEL chooses and renames
# the verified result into place, which leaves the statement independent of the request.
SHARD_FILE_NAME_LIMIT = 128
STAGING_SUFFIX = ".staging-"
RETIRED_SUFFIX = ".retired-"
SWAP_JOURNAL_SUFFIX = ".swap-journal"
# The database engine's own derived names, which belong to the shard rather than to any caller.
SHARD_SIDECAR_SUFFIXES = ("-wal", "-shm", "-journal")


def _reserved_shard_name(value: str, shard_name: str) -> bool:
    """True for every name the funnel owns: the shard, the engine's sidecars, and this module's own
    cutover artefacts.

    Reserving only ``shard_name`` left the whole derived namespace open, and the sweeps that resolve
    a cutover at the next funnel start are what made that dangerous. Both halves were measured on a
    real funnel. With the shard MISSING, a snapshot named ``<shard>.retired-<hex>`` was the single
    unambiguous candidate and was renamed ONTO the shard — a caller-supplied database installed as
    the corpus. With the shard PRESENT, the same name was deleted as litter, silently discarding the
    artefact a backup was about to store. ``<shard>-wal`` is refused for a plainer reason: a
    database written there sits exactly where the live shard's log belongs.
    """
    if value in (shard_name, shard_name + SWAP_JOURNAL_SUFFIX):
        return True
    if any(value == shard_name + suffix for suffix in SHARD_SIDECAR_SUFFIXES):
        return True
    return value.startswith((shard_name + STAGING_SUFFIX, shard_name + RETIRED_SUFFIX))


def _shard_file_name(args: dict[str, Any], field: str, code: str, shard_name: str) -> str:
    """One bounded bare filename in the shard's own directory, or a coded denial.

    ``..`` is refused explicitly rather than left to the bare-name rule: ``Path("..").name`` is
    ``".."``, so a relative-parent name passes "the name equals its own basename" and used to be
    caught only incidentally, by the destination already existing.
    """
    value = args.get(field)
    if not isinstance(value, str) or not value or len(value) > SHARD_FILE_NAME_LIMIT:
        raise KaizenDenied(
            code,
            {"field": field, "expected": f"bare filename of 1..{SHARD_FILE_NAME_LIMIT} characters",
             "received": str(value)[:120]},
            exit_code=2,
        )
    if value != Path(value).name or value in (".", "..") \
            or _reserved_shard_name(value, shard_name):
        raise KaizenDenied(
            code,
            {"field": field,
             "expected": "a bare filename beside the shard, outside the shard's own namespace",
             "received": value[:120]},
            exit_code=2,
        )
    return value


def _verify_shard_copy(path: Path) -> dict[str, Any] | None:
    """Prove a freshly written shard copy is a complete standalone database, or refuse it.

    Two jobs in one open, because both need the same connection. ``integrity_check`` is what makes
    the artefact a *consistent* copy rather than whatever the write produced -- K3 stores this file
    against its hash and never reads it again until a restore needs it. The checkpoint then folds
    the log this probe's own open created, so what the caller moves is a single file: a main
    database plus a stray ``-wal`` is both an incomplete snapshot and litter in the shard directory.
    """
    import turso

    # Existence first, and it is not a formality: ``turso.connect`` CREATES a missing database, so a
    # probe that simply opened the path would manufacture the very file it is meant to verify and
    # then certify it. Measured on this handler before the check existed — a ``VACUUM INTO`` whose
    # output landed elsewhere produced ``{"status": "OK", "bytes": 0, "sha256": "e3b0c442…"}``, the
    # hash of empty input, under the caller's name. This is what makes an ``OK`` here a statement
    # about bytes the VACUUM actually wrote.
    if not path.is_file() or path.stat().st_size == 0:
        return _deny("DENIED_VECTOR_SNAPSHOT_INTEGRITY",
                     error="the copy was not written to the path the funnel named")
    try:
        probe = turso.connect(str(path), isolation_level=None)
        try:
            verdict = probe.execute("PRAGMA integrity_check").fetchone()
            probe.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
        finally:
            probe.close()
    except Exception as error:
        return _deny("DENIED_VECTOR_SNAPSHOT_INTEGRITY", error=str(error)[:300])
    for suffix in ("-wal", "-shm"):
        sidecar = path.parent / (path.name + suffix)
        if sidecar.exists():
            sidecar.unlink()
    if not verdict or str(verdict[0]).lower() != "ok":
        return _deny("DENIED_VECTOR_SNAPSHOT_INTEGRITY", result=str(verdict)[:200])
    return None


def _discard_shard_copy(path: Path) -> None:
    """Remove a staging copy, and any sidecar it left, that never became a caller's snapshot."""
    for candidate in (path, path.with_name(path.name + "-wal"), path.with_name(path.name + "-shm")):
        try:
            candidate.unlink(missing_ok=True)
        except OSError:
            pass


def sweep_retired_shards(shard_path: Path) -> dict[str, Any]:
    """Resolve the ``.retired-<hex>`` residue a cutover leaves beside ``shard_path``.

    Two states that need opposite answers.

    With the shard PRESENT the cutover completed and a retired file is litter. It is deleted here
    rather than by the funnel that made it, because on Windows pyturso's closed-connection handle
    keeps the file delete-pending until that process exits — the funnel that retired a shard is the
    one process that can never unlink it, and the next one is the first that can.

    With the shard MISSING the process died between the two renames and the retired file is the
    corpus's ONLY database. Deleting it would turn an interrupted cutover into data loss, so a single
    unambiguous candidate is renamed back. More than one candidate is not guessed at: nothing is
    deleted and nothing is promoted, and every artefact stays where an owner can inspect it.
    """
    prefix = shard_path.name + RETIRED_SUFFIX
    try:
        # Sidecars are excluded from the CANDIDATE set and travel with the database they belong to:
        # counting ``X-wal`` as a second candidate would make an ordinary residue look ambiguous and
        # block the recovery below.
        residue = sorted(entry for entry in shard_path.parent.iterdir()
                         if entry.name.startswith(prefix) and entry.is_file()
                         and not entry.name.endswith(("-wal", "-shm")))
    except OSError:
        return {"restored": None, "removed": [], "pending": []}
    if not residue:
        return {"restored": None, "removed": [], "pending": []}
    if not shard_path.exists():
        if len(residue) != 1:
            return {"restored": None, "removed": [], "pending": [item.name for item in residue]}
        try:
            os.rename(residue[0], shard_path)
        except OSError:
            return {"restored": None, "removed": [], "pending": [residue[0].name]}
        for suffix in ("-wal", "-shm"):
            _move_quietly(residue[0].with_name(residue[0].name + suffix),
                          shard_path.with_name(shard_path.name + suffix))
        return {"restored": residue[0].name, "removed": [], "pending": []}
    removed: list[str] = []
    pending: list[str] = []
    for item in residue:
        try:
            os.unlink(item)
        except OSError:
            pending.append(item.name)
            continue
        removed.append(item.name)
        for suffix in ("-wal", "-shm"):
            try:
                item.with_name(item.name + suffix).unlink(missing_ok=True)
            except OSError:
                pass
    return {"restored": None, "removed": removed, "pending": pending}


def discard_stale_staging(shard_path: Path) -> list[str]:
    """Remove any ``.staging-<hex>`` copy an interrupted ``vector/snapshot`` left beside the shard.

    Unconditionally discardable, and that is the difference from a retired file: a staging copy is by
    construction a COPY of the shard that no caller has ever been told about, so it can never be the
    only surviving database. It exists because the snapshot writes under a name the funnel owns and
    publishes the caller's name only after the copy verifies; a funnel killed mid-VACUUM leaves one,
    and the client cannot clean it up because it never learned the name.
    """
    prefix = shard_path.name + STAGING_SUFFIX
    try:
        stale = sorted(entry for entry in shard_path.parent.iterdir()
                       if entry.name.startswith(prefix) and entry.is_file())
    except OSError:
        return []
    removed: list[str] = []
    for item in stale:
        if item.name.endswith(("-wal", "-shm")):
            continue
        _discard_shard_copy(item)
        if not item.exists():
            removed.append(item.name)
    return removed


def _swap_journal(shard_path: Path) -> Path:
    return shard_path.with_name(shard_path.name + SWAP_JOURNAL_SUFFIX)


def _unlink_quietly(path: Path) -> None:
    """Remove a marker whose absence is the normal case and whose removal must never raise."""
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


def _record_swap_intent(shard_path: Path, retired: Path, candidate: Path) -> Path:
    """Name the two files of a cutover BEFORE the first rename moves either of them.

    The directory alone cannot answer "which ``.retired-`` file is the corpus" once more than one
    exists, and more than one is the ordinary Windows shape: pyturso never releases a closed
    connection's handle, so the funnel that retires a shard is the one process that can never unlink
    it, and a later interrupted cutover finds the previous one's litter still beside it.
    ``sweep_retired_shards`` is right to refuse to guess between them, but refusing leaves the shard
    NAME empty, and ``FunnelService`` then creates a database there — the corpus comes back looking
    healthy and empty rather than broken.

    A write rather than a rename, deliberately: ``tests/_crash_seams.py``'s ``SWAP_PHASES`` locates
    the cutover boundaries by counting renames inside the shard directory, so adding one would move
    the ordinals its drills are pinned to.
    """
    journal = _swap_journal(shard_path)
    journal.write_text(json.dumps({"retired": retired.name, "replacement": candidate.name}),
                       encoding="utf-8")
    return journal


def resolve_swap_journal(shard_path: Path) -> dict[str, Any]:
    """Settle an interrupted cutover from its recorded intent, before the shard is opened.

    Runs ahead of ``sweep_retired_shards`` and answers the case that sweep cannot: the retired file
    is identified by NAME rather than by being the only candidate, so litter beside it changes
    nothing. A shard already in place means the cutover ended — installed, or rolled back by the
    funnel itself — and the intent is spent.

    The journal is a marker, never an instruction. Only a name this funnel could itself have
    minted is acted on, so a hand-written journal cannot make the next start install a database of
    someone else's choosing.
    """
    journal = _swap_journal(shard_path)
    try:
        record = json.loads(journal.read_text(encoding="utf-8"))
    except OSError:
        return {"state": "none", "restored": None}
    except ValueError:
        record = {}
    if shard_path.exists():
        _unlink_quietly(journal)
        return {"state": "stale", "restored": None}
    retired = record.get("retired") if isinstance(record, dict) else None
    prefix = shard_path.name + RETIRED_SUFFIX
    if not isinstance(retired, str) or Path(retired).name != retired \
            or not retired.startswith(prefix):
        return {"state": "unresolved", "restored": None}
    source = shard_path.parent / retired
    if not source.is_file():
        return {"state": "unresolved", "restored": None}
    try:
        os.rename(source, shard_path)
    except OSError:
        return {"state": "unresolved", "restored": None}
    for suffix in ("-wal", "-shm"):
        _move_quietly(source.with_name(source.name + suffix),
                      shard_path.with_name(shard_path.name + suffix))
    _unlink_quietly(journal)
    return {"state": "restored", "restored": retired}


def _move_quietly(source: Path, target: Path) -> None:
    """Carry a sidecar along with the database it belongs to; its absence is the normal case.

    The cutover unlinks both sidecars before it renames, so a genuine residue has none. Moving one
    that does exist costs nothing and keeps any committed-but-uncheckpointed frame with its file.
    """
    try:
        if source.exists() and not target.exists():
            os.rename(source, target)
    except OSError:
        pass


class FunnelService:
    """Shard connection + serialized op dispatch for one corpus."""

    def __init__(self, corpus_id: str, corpus_type: str, shard_path: Path) -> None:
        import turso

        self.corpus_id = corpus_id
        self.corpus_type = corpus_type
        self.shard_path = shard_path
        shard_path.parent.mkdir(parents=True, exist_ok=True)
        # Autocommit: pyturso's default DEFERRED isolation leaves an implicit transaction open after
        # any bare DML (the schema seed, every single-statement typed op), which both breaks the next
        # BEGIN IMMEDIATE block and defers durability to close. Single statements must commit at
        # once; multi-statement groups bracket themselves with explicit BEGIN IMMEDIATE...COMMIT.
        self.conn = turso.connect(str(shard_path), isolation_level=None)
        ensure_shard_schema(self.conn, corpus_type)
        self.lock = threading.Lock()
        # Per-run identity: minted here so the value a client reads from the identity file and the
        # value it gets back from ``ping`` come from one object with one lifetime. A successor on
        # the same pid mints a different one, which is what makes pid reuse detectable.
        self.nonce = secrets.token_hex(16)
        self.last_op = time.monotonic()
        self.stop_event = threading.Event()
        # Set once, by ``_reopen_shard``, when this funnel no longer holds an open shard. Every
        # later operation answers with THIS denial instead of running against a closed connection.
        self.unusable: dict[str, Any] | None = None

    def close(self) -> None:
        try:
            self.conn.close()
        except Exception:
            pass

    # --- op handlers -------------------------------------------------------

    def ping_payload(self) -> dict[str, Any]:
        """Answer with the identity this funnel published, so a client can prove they are the same.

        Every field here has a counterpart in the identity file; ``identity_agrees`` is the single
        place that compares them.
        """
        return {"status": "OK", "protocol": FUNNEL_PROTOCOL, "corpus_id": self.corpus_id,
                "corpus_type": self.corpus_type, "pid": os.getpid(), "nonce": self.nonce,
                "idle_seconds": round(time.monotonic() - self.last_op, 3)}

    def dispatch(self) -> dict[str, Any]:
        """Every versioned operation this funnel serves, mapped to its handler.

        Named rather than inlined into ``handle`` so the wire surface is one readable object that a
        test can enumerate: the zero-call-site proof asserts a removed operation is absent from THIS
        mapping rather than from a source reading of it, and the protocol fuzz discovers what to fuzz
        from it rather than from a list somebody has to remember to extend.
        """
        return {
            "vector/status": self._status,
            "vector/search": self._search,
            "vector/upsert": self._upsert,
            "vector/purge-test": self._purge_test,
            "vector/id-page": self._id_page,
            "vector/status-projection": self._status_projection,
            "vector/build-state": self._build_state,
            "vector/profile-read": self._profile_read,
            "vector/file-status-page": self._file_status_page,
            "vector/integrity-facts": self._integrity_facts,
            "vector/self-smoke": self._self_smoke,
            "vector/evidence-chunk-page": self._evidence_chunk_page,
            "vector/evidence-chunk-read": self._evidence_chunk_read,
            "vector/build-commit": self._build_commit,
            "vector/build-rollback": self._build_rollback,
            "vector/build-prepare": self._build_prepare,
            "vector/build-transition": self._build_transition,
            "vector/build-expectations": self._build_expectations,
            "vector/file-status-write": self._file_status_write,
            "vector/calibration-sample": self._calibration_sample,
            "vector/profile-validate": self._profile_validate,
            "vector/profile-counts": self._profile_counts,
            "vector/promote": self._promote,
            "vector/maintenance-apply": self._maintenance_apply,
            "vector/converge": self._converge,
            "vector/evidence-prune": self._evidence_prune,
            "vector/pragma": self._pragma,
            "vector/swap": self._swap,
            "vector/snapshot": self._snapshot,
        }

    def _protocol_denial(self, request: dict[str, Any]) -> dict[str, Any] | None:
        """Refuse a request whose wire version is not exactly this funnel's (ARC-064, P-01).

        Checked BEFORE the operation is looked up, which is the whole point: a client built against
        the SQL-bearing surface asks for ``vector/exec``, and answering ``DENIED_VECTOR_OP_UNKNOWN``
        would describe a typo when its real problem is its version. It also means no stale request
        can reach a handler even if a later edit reintroduces one.

        ``True`` equals ``1`` in Python, so the version is type-checked as well as compared. The
        denial is deliberately NOT retryable: an out-of-date client retrying cannot become current.
        """
        version = request.get("protocol")
        if isinstance(version, bool) or not isinstance(version, int) or version != FUNNEL_PROTOCOL:
            return _deny(
                "DENIED_VECTOR_PROTOCOL_VERSION",
                op=str(request.get("op") or ""),
                expected_protocol=FUNNEL_PROTOCOL,
                received_protocol=version,
                required_action="rebuild the client against this engine's vector funnel protocol",
            )
        return None

    def handle(self, request: dict[str, Any]) -> dict[str, Any]:
        op = str(request.get("op") or "")
        args = request.get("args") or {}
        if op not in UNVERSIONED_OPS:
            stale = self._protocol_denial(request)
            if stale is not None:
                return stale
        if op == "ping":
            return self.ping_payload()
        if op == "shutdown":
            # A caller that names a run is asking to stop THAT run, and gets refused by any other:
            # the per-run nonce is the only field that separates "stop the funnel I started" from
            # "stop whatever holds this corpus now", because a successor on a recycled pid mints a
            # fresh one. Checking it here rather than in the client is what closes the gap between
            # deciding to stop a funnel and the request arriving at its successor.
            # An UNNAMED shutdown keeps its original meaning -- the operator's deliberate "stop
            # whatever holds this corpus" (``code_vectors/legacy_reset.reset_legacy_corpus``).
            named = args.get("nonce")
            if named is not None and str(named) != self.nonce:
                return _deny("DENIED_VECTOR_SHUTDOWN_IDENTITY", corpus_id=self.corpus_id)
            self.stop_event.set()
            return {"status": "OK", "stopping": True}
        if self.unusable is not None:
            # Answered before the operation is looked up and before the lock is taken: a funnel that
            # could not reopen its shard has nothing to serialize, and the one thing it must not do
            # is report a generic ERROR per request while the daemon keeps answering. ``ping`` and
            # ``shutdown`` are already handled above, so an operator can still see it and stop it.
            return dict(self.unusable, op=op)
        handler = self.dispatch().get(op)
        if handler is None:
            return _deny("DENIED_VECTOR_OP_UNKNOWN", op=op)
        acquired = self.lock.acquire(timeout=30.0)
        if not acquired:
            return _deny("DENIED_VECTOR_FUNNEL_BUSY", retryable=True)
        try:
            self.last_op = time.monotonic()
            return handler(args)
        except KaizenDenied as denied:
            # ``payload()`` is the denial's own shape; the attribute is ``fields``, and spelling it
            # ``details`` here used to raise AttributeError instead of answering. Every typed field
            # and precondition refusal reaches this branch (``_read_field``, ``_precondition``,
            # ``_Fields.deny``), so a misspelling here would swallow the whole denial vocabulary.
            return denied.payload()
        except Exception as error:  # surface, never crash the daemon on one bad op
            return {"status": "ERROR", "code": "ERROR_VECTOR_OP", "op": op, "error": str(error)[:500]}
        finally:
            self.last_op = time.monotonic()
            self.lock.release()

    def _status(self, _args: dict[str, Any]) -> dict[str, Any]:
        out: dict[str, Any] = {"status": "OK", "corpus_id": self.corpus_id, "corpus_type": self.corpus_type,
                               "shard_bytes": self.shard_path.stat().st_size if self.shard_path.exists() else 0}
        if self.corpus_type == "evidence":
            rows = self.conn.execute(
                "SELECT embedding_model, COUNT(*) FROM chunk_embeddings GROUP BY embedding_model"
            ).fetchall()
            out["models"] = [{"embedding_model": r[0], "rows": r[1]} for r in rows]
        else:
            build = self.conn.execute("SELECT * FROM code_vector_build_status_view").fetchall()
            warn = self.conn.execute("SELECT * FROM code_vector_warning_view").fetchall()
            out["build_status_rows"] = [list(r) for r in build]
            out["warning_rows"] = [list(r) for r in warn]
        return out

    def _search(self, args: dict[str, Any]) -> dict[str, Any]:
        probe = decode_blob(str(args["vector_b64"]))
        limit = max(1, min(int(args.get("limit") or 20), 256))
        if self.corpus_type == "evidence":
            model = str(args["embedding_model"])
            where, params = "embedding_model = ?", [model]
            if "is_test" in args and args["is_test"] is not None:
                where += " AND is_test = ?"
                params.append(int(args["is_test"]))
            rows = self.conn.execute(
                f"SELECT chunk_id, vector_distance_cos(embedding, ?) AS dist FROM chunk_embeddings"
                f" WHERE {where} ORDER BY dist ASC LIMIT ?",
                (probe, *params, limit),
            ).fetchall()
            return {"status": "OK", "results": [{"chunk_id": r[0], "distance": r[1]} for r in rows]}
        table = VECTOR_TABLES.get((str(args.get("scope")), str(args.get("storage") or "float32")))
        if table is None:
            return _deny("DENIED_VECTOR_SCOPE_UNKNOWN", scope=args.get("scope"), storage=args.get("storage"))
        key = "file_id" if "file" in table else "line_id"
        rows = self.conn.execute(
            f"SELECT {key}, vector_distance_cos(vector, ?) AS dist FROM {table}"
            f" WHERE profile_key = ? ORDER BY dist ASC LIMIT ?",
            (probe, int(args["profile_key"]), limit),
        ).fetchall()
        return {"status": "OK", "results": [{"id": r[0], "distance": r[1]} for r in rows]}

    def _upsert(self, args: dict[str, Any]) -> dict[str, Any]:
        mode = str(args.get("mode") or "replace")
        if mode not in ("replace", "ignore"):
            return _deny("DENIED_VECTOR_UPSERT_MODE", mode=mode)
        verb = "INSERT OR REPLACE" if mode == "replace" else "INSERT OR IGNORE"
        rows = list(args.get("rows") or [])
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            if self.corpus_type == "evidence":
                for row in rows:
                    self.conn.execute(
                        f"{verb} INTO chunk_embeddings (chunk_id, embedding_model, dim, embedding, created_at, is_test)"
                        " VALUES (?, ?, ?, ?, ?, ?)",
                        (str(row["chunk_id"]), str(row["embedding_model"]), int(row["dim"]),
                         decode_blob(str(row["embedding_b64"])), str(row["created_at"]), int(row.get("is_test") or 0)),
                    )
            else:
                table = VECTOR_TABLES.get((str(args.get("scope")), str(args.get("storage") or "float32")))
                if table is None:
                    self.conn.execute("ROLLBACK")
                    return _deny("DENIED_VECTOR_SCOPE_UNKNOWN", scope=args.get("scope"), storage=args.get("storage"))
                key = "file_id" if "file" in table else "line_id"
                profile_key = int(args["profile_key"])
                for row in rows:
                    self.conn.execute(
                        f"{verb} INTO {table} (profile_key, {key}, vector) VALUES (?, ?, ?)",
                        (profile_key, int(row["id"]), decode_blob(str(row["vector_b64"]))),
                    )
            self.conn.execute("COMMIT")
        except Exception:
            try:
                self.conn.execute("ROLLBACK")
            except Exception:
                pass
            raise
        return {"status": "OK", "rows": len(rows)}

    def _purge_test(self, _args: dict[str, Any]) -> dict[str, Any]:
        if self.corpus_type != "evidence":
            return {"status": "OK", "deleted": 0}
        self.conn.execute("BEGIN IMMEDIATE")
        cursor = self.conn.execute("DELETE FROM chunk_embeddings WHERE is_test = 1")
        deleted = getattr(cursor, "rowcount", 0)
        self.conn.execute("COMMIT")
        return {"status": "OK", "deleted": deleted}

    def _id_page(self, args: dict[str, Any]) -> dict[str, Any]:
        """One keyset-ordered page of DISTINCT owner ids from a typed vector payload table.

        The typed replacement for an unbounded ``SELECT line_id FROM code_vector_line_f32``. That
        statement serialises the whole corpus into one response, and the transport REFUSES an
        oversized frame rather than truncating it, so the caller is denied with PAYLOAD_TOO_LARGE
        and the scan fails outright. No table name and no SQL crosses the wire here — scope and
        storage select the table on this side, from this module's own closed mapping, which is what
        kept the op usable after the SQL-bearing endpoints were removed.

        DISTINCT is load-bearing twice. The primary key is ``(profile_key, owner_id)``, so one id
        can carry a vector per profile: the callers this replaces collapsed that with a Python set
        and counted each id once, and row-wise paging would both over-count and break the keyset,
        because a page boundary landing between two rows for the same id drops the second one.
        """
        table = VECTOR_TABLES.get((str(args.get("scope")), str(args.get("storage") or "float32")))
        if table is None or self.corpus_type == "evidence":
            return _deny("DENIED_VECTOR_SCOPE_UNKNOWN", scope=args.get("scope"),
                         storage=args.get("storage"), corpus_type=self.corpus_type)
        column = "file_id" if "file" in table else "line_id"
        clauses: list[str] = []
        params: list[Any] = []
        if args.get("after") is not None:
            clauses.append(f"{column} > ?")
            params.append(int(args["after"]))
        if args.get("profile_key") is not None:
            clauses.append("profile_key = ?")
            params.append(int(args["profile_key"]))
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        limit = max(1, min(int(args.get("limit") or ID_PAGE_ROWS), ID_PAGE_ROWS))
        rows = self.conn.execute(
            f"SELECT DISTINCT {column} FROM {table}{where} ORDER BY {column} LIMIT ?",
            (*params, limit),
        ).fetchall()
        return {"status": "OK", "column": column, "ids": [int(row[0]) for row in rows]}

    # --- typed read operations (ARC-064) ------------------------------------

    def _require_corpus(self, expected: str, op: str) -> None:
        """A lane read on the wrong corpus is a denial, never an empty answer.

        An empty answer here would read as "this corpus holds no such facts", which is a claim about
        data that was never opened — the shape ARC-063 refuses for the status surface and the same
        mistake anywhere else.
        """
        if self.corpus_type != expected:
            raise KaizenDenied(
                "DENIED_VECTOR_READ_CORPUS",
                {"op": op, "corpus_type": self.corpus_type, "expected_corpus_type": expected},
                exit_code=2,
            )

    def _status_projection(self, args: dict[str, Any]) -> dict[str, Any]:
        """Bell warnings, the build row, and the maintenance watermark in ONE round trip.

        ARC-063 bars a status read from starting or prolonging a funnel, so the three facts a Q12
        status needs may not cost three requests. The watermark rides the build statement through
        the same LEFT JOIN the caller used to write by hand: ``ensure_shard_schema`` seeds the
        build-control and watermark singletons together on every open, so the two rows are present
        or absent as a pair.
        """
        _require_read_schema(args)
        self._require_corpus("code", "vector/status-projection")
        limit = _read_limit(args, STATUS_WARNING_ROWS)
        warnings = self.conn.execute(_WARNING_PAGE_SQL, (limit,)).fetchall()
        build = self.conn.execute(_BUILD_STATUS_SQL).fetchone()
        applied = None if build is None or build[10] is None else int(build[10])
        return {"status": "OK", "warning_columns": list(WARNING_COLUMNS),
                "build_columns": list(BUILD_STATUS_COLUMNS),
                "warnings": [[_wire(value) for value in row] for row in warnings],
                "build": None if build is None else [_wire(value) for value in build[:10]],
                "applied_revision": applied}

    def _build_state(self, args: dict[str, Any]) -> dict[str, Any]:
        """The build-control singleton, the maintenance watermark, and one calibration row.

        Three singletons rather than three ops because every caller that wants one of them is
        deciding about a build, and a second round trip inside that decision is a second chance for
        the state to move underneath it.
        """
        _require_read_schema(args)
        self._require_corpus("code", "vector/build-state")
        layout = _read_text(args, "storage_layout_id")
        control = self.conn.execute(_BUILD_CONTROL_SQL).fetchone()
        watermark = self.conn.execute(_WATERMARK_SQL).fetchone()
        calibration = (
            self.conn.execute(_CALIBRATION_SQL, (layout,)).fetchone() if layout is not None else None
        )
        return {
            "status": "OK",
            "control_columns": list(BUILD_CONTROL_COLUMNS),
            "calibration_columns": list(CALIBRATION_COLUMNS),
            "control": None if control is None else [_wire(value) for value in control],
            "calibration": None if calibration is None else [_wire(v) for v in calibration],
            "applied_revision": None if watermark is None else int(watermark[0]),
        }

    def _profile_read(self, args: dict[str, Any]) -> dict[str, Any]:
        """One scope's profile rows, each carrying its own payload row count, plus the next free key.

        The filters are the three exact equalities the call sites need, ANDed. The caller names a
        FIELD; this module owns the identifier and the operator, which is what separates a typed
        filter from the free-form ``where`` ARC-064 forbids.

        ``payload_rows`` is a correlated subquery on the profile's own ``storage_type`` rather than a
        COUNT per profile: the sites this replaces paid one extra round trip per profile inside a
        loop, and that N+1 disappears here rather than moving into the funnel.
        """
        _require_read_schema(args)
        self._require_corpus("code", "vector/profile-read")
        scope = _read_text(args, "scope", allowed=VECTOR_SCOPES, required=True)
        clauses: list[str] = []
        params: list[Any] = []
        for field, value in (
            ("profile_key", _read_int(args, "profile_key")),
            ("profile_id", _read_text(args, "profile_id")),
            ("state", _read_text(args, "state", allowed=PROFILE_STATES)),
        ):
            if value is not None:
                clauses.append(_PROFILE_FILTER_SQL[field])
                params.append(value)
        limit = _read_limit(args, PROFILE_ROWS)
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self.conn.execute(
            f"{_PROFILE_PAGE_SQL[scope]}{where} ORDER BY p.profile_key LIMIT ?",
            (*params, limit),
        ).fetchall()
        # Over the WHOLE table, never the filtered set: this is the key a new profile claims, and a
        # filtered maximum would hand out one that already exists.
        next_key = int(self.conn.execute(_NEXT_PROFILE_KEY_SQL[scope]).fetchone()[0])
        return {"status": "OK", "columns": list(PROFILE_COLUMNS),
                "profiles": [[_wire(value) for value in row] for row in rows],
                "next_profile_key": next_key}

    def _file_status_page(self, args: dict[str, Any]) -> dict[str, Any]:
        """One keyset page of ``code_vector_file_status``, ordered on its own PRIMARY KEY.

        ``vector/id-page`` cannot serve this: it maps only the four vector payload tables, and a
        single-column cursor would drop rows at a page boundary whenever one file carries a status
        row per profile. The cursor is therefore the full ``(profile_key, file_id)`` pair.
        """
        _require_read_schema(args)
        self._require_corpus("code", "vector/file-status-page")
        profile_key = _read_int(args, "profile_key")
        states = _read_text_set(args, "states", FILE_STATUS_STATES, cap=len(FILE_STATUS_STATES))
        cursor = _read_cursor(args, ("int", "int"))
        limit = _read_limit(args, FILE_STATUS_ROWS)
        clauses: list[str] = []
        params: list[Any] = []
        if cursor is not None:
            clauses.append(_FILE_STATUS_CURSOR_SQL)
            params.extend((cursor[0], cursor[0], cursor[1]))
        if profile_key is not None:
            clauses.append("profile_key=?")
            params.append(profile_key)
        if states is not None:
            # The placeholder run comes from the validated list's LENGTH, never from its data.
            clauses.append(f"state IN ({','.join('?' for _ in states)})")
            params.extend(states)
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self.conn.execute(
            f"{_FILE_STATUS_PAGE_SQL}{where}{_FILE_STATUS_ORDER_SQL}", (*params, limit),
        ).fetchall()
        return {"status": "OK", "columns": list(FILE_STATUS_COLUMNS),
                "rows": [[_wire(value) for value in row] for row in rows]}

    def _integrity_facts(self, args: dict[str, Any]) -> dict[str, Any]:
        """One paged page of a named K1 vector-plane fact.

        The caller names a FACT from a closed vocabulary; the statement, its ordering, and its
        keyset live here. Paging is what makes these usable at corpus scale — the legs they replace
        materialised every violating row into one response, which the transport refuses rather than
        truncates once a build covers the repository.
        """
        _require_read_schema(args)
        self._require_corpus("code", "vector/integrity-facts")
        fact = _read_text(args, "fact", allowed=INTEGRITY_FACTS, required=True)
        limit = _read_limit(args, FACT_ROWS)
        if fact == "capacity_projection":
            cursor = _read_cursor(args, ("text",))
            where = f" WHERE {_FACT_CAPACITY_CURSOR}" if cursor else ""
            params: tuple[Any, ...] = (*(cursor or ()), limit)
            sql = f"{_FACT_CAPACITY_SQL}{where}{_FACT_CAPACITY_ORDER}"
        elif fact == "file_status_shape":
            cursor = _read_cursor(args, ("int", "int"))
            where = f" AND {_FACT_FILE_STATUS_CURSOR}" if cursor else ""
            params = (*((cursor[0], cursor[0], cursor[1]) if cursor else ()), limit)
            sql = f"{_FACT_FILE_STATUS_SQL}{where}{_FACT_FILE_STATUS_ORDER}"
        elif fact == "payload_without_status":
            storage = _read_text(args, "storage", allowed=frozenset(STORAGE_SUFFIX), required=True)
            cursor = _read_cursor(args, ("int", "int"))
            where = f" AND {_FACT_PAYLOAD_WITHOUT_STATUS_CURSOR}" if cursor else ""
            params = (*((cursor[0], cursor[0], cursor[1]) if cursor else ()), limit)
            sql = (f"{_FACT_PAYLOAD_WITHOUT_STATUS_SQL[storage]}{where}"
                   f"{_FACT_PAYLOAD_WITHOUT_STATUS_ORDER}")
        else:
            scope = _read_text(args, "scope", allowed=VECTOR_SCOPES, required=True)
            storage = _read_text(args, "storage", allowed=frozenset(STORAGE_SUFFIX), required=True)
            cursor = _read_cursor(args, ("int", "int"))
            where = f" AND {_FACT_TYPED_PAYLOAD_CURSOR[scope]}" if cursor else ""
            params = (storage, STORAGE_WIDTH[storage],
                      *((cursor[0], cursor[0], cursor[1]) if cursor else ()), limit)
            sql = (f"{_FACT_TYPED_PAYLOAD_SQL[(scope, storage)]}{where}"
                   f"{_FACT_TYPED_PAYLOAD_ORDER[scope]}")
        rows = self.conn.execute(sql, params).fetchall()
        return {"status": "OK", "fact": fact, "columns": list(FACT_COLUMNS[fact]),
                "rows": [[_wire(value) for value in row] for row in rows]}

    def _self_smoke(self, args: dict[str, Any]) -> dict[str, Any]:
        """One native cosine self-distance sample from a profile's payload.

        ``vector_distance_cos(vector, vector)`` is the promotion smoke test: a stored vector must be
        at zero distance from itself, or the payload the funnel is about to serve is not what the
        builder wrote. The op returns the NUMBER, never a verdict — the tolerance belongs to the
        caller that is deciding whether to promote, and burying it here would hide it.

        ``None`` when the profile holds no payload, which is not a failure: a profile with nothing
        to sample has nothing to contradict.
        """
        _require_read_schema(args)
        self._require_corpus("code", "vector/self-smoke")
        scope = _read_text(args, "scope", allowed=VECTOR_SCOPES, required=True)
        storage = _read_text(args, "storage", allowed=frozenset(STORAGE_SUFFIX), required=True)
        profile_key = _read_int(args, "profile_key", required=True)
        row = self.conn.execute(_SELF_SMOKE_SQL[(scope, storage)], (profile_key,)).fetchone()
        return {"status": "OK",
                "owner_id": None if row is None else int(row[0]),
                "self_distance": None if row is None else float(row[1])}

    def _evidence_chunk_page(self, args: dict[str, Any]) -> dict[str, Any]:
        """One keyset page of ``chunk_embeddings``, optionally narrowed to one embedding model.

        Two orderings, because the two callers need different cursors and a single-column cursor
        over the whole table would stop at the first model boundary. With a model the keyset is
        ``chunk_id`` alone, riding the covering ``(embedding_model, chunk_id)`` index; without one
        it is the pair, so an unfiltered walk crosses every model exactly once.

        Embeddings are omitted unless asked for, and the row cap drops by two orders of magnitude
        when they are: one 4096-dimension float32 vector is about 21.9 KB of base64, so the same
        page size would exceed the frame the transport refuses.
        """
        _require_read_schema(args)
        self._require_corpus("evidence", "vector/evidence-chunk-page")
        model = _read_text(args, "embedding_model")
        vectors = _read_flag(args, "include_embedding")
        limit = _read_limit(args, CHUNK_VECTOR_ROWS if vectors else CHUNK_ROWS)
        clauses: list[str] = []
        params: list[Any] = []
        if model is not None:
            clauses.append("embedding_model=?")
            params.append(model)
            cursor = _read_cursor(args, ("text",))
            if cursor is not None:
                clauses.append("chunk_id>?")
                params.append(cursor[0])
            order = _CHUNK_MODEL_ORDER
        else:
            cursor = _read_cursor(args, ("text", "text"))
            if cursor is not None:
                clauses.append("(embedding_model>? OR (embedding_model=? AND chunk_id>?))")
                params.extend((cursor[0], cursor[0], cursor[1]))
            order = _CHUNK_ALL_ORDER
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self.conn.execute(
            f"{_CHUNK_PAGE_SQL[vectors]}{where}{order}", (*params, limit),
        ).fetchall()
        columns = (*CHUNK_COLUMNS, "embedding") if vectors else CHUNK_COLUMNS
        return {"status": "OK", "columns": list(columns),
                "chunks": [[_wire(value) for value in row] for row in rows]}

    def _evidence_chunk_read(self, args: dict[str, Any]) -> dict[str, Any]:
        """Every indexed row for a bounded set of chunk ids, across models.

        The id set bounds the REQUEST, which ARC-064 caps alongside the response; a larger set is
        refused here and batched by the client rather than encoded into a frame the transport would
        replace with PAYLOAD_TOO_LARGE.
        """
        _require_read_schema(args)
        self._require_corpus("evidence", "vector/evidence-chunk-read")
        chunk_ids = _read_id_set(args, "chunk_ids", cap=CHUNK_ID_REQUEST_ROWS)
        vectors = _read_flag(args, "include_embedding")
        # The placeholder run comes from the validated set's LENGTH, never from its data.
        placeholders = ",".join("?" for _ in chunk_ids)
        rows = self.conn.execute(
            f"{_CHUNK_PAGE_SQL[vectors]} WHERE chunk_id IN ({placeholders}) "
            "ORDER BY chunk_id,embedding_model",
            chunk_ids,
        ).fetchall()
        columns = (*CHUNK_COLUMNS, "embedding") if vectors else CHUNK_COLUMNS
        return {"status": "OK", "columns": list(columns),
                "chunks": [[_wire(value) for value in row] for row in rows]}

    # --- typed mutation operations (ARC-064) --------------------------------

    def _transaction(self, apply: Any) -> dict[str, Any]:
        """One BEGIN IMMEDIATE...COMMIT around ``apply``, with the ROLLBACK path every op shares.

        A precondition raised inside ``apply`` therefore reaches the ROLLBACK, so a compound
        read-check-write returns only after commit or rollback and never in between (ARC-064).
        """
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            result = apply() or {}
            self.conn.execute("COMMIT")
        except Exception:
            try:
                self.conn.execute("ROLLBACK")
            except Exception:
                pass
            raise
        return {"status": "OK", **result}

    def _expect(self, sql: str, params: tuple[Any, ...], name: str, *, rows: int = 1,
                **facts: Any) -> None:
        """Test one typed precondition INSIDE the open transaction; raise to roll the batch back."""
        observed = len(self.conn.execute(sql, params).fetchall())
        if observed != rows:
            raise _precondition(name, expected_rows=rows, observed_rows=observed, **facts)

    def _build_commit(self, args: dict[str, Any]) -> dict[str, Any]:
        """Commit one file vector, or one bounded batch of line vectors, behind the build fence.

        The fence is a typed FIELD — the revision and lease token the caller believes it holds — and
        the funnel tests it as the leading statement of the same transaction that writes, so the
        build-control state cannot move between the check and the writes it authorizes. The committed
        count is re-derived by the same statement that stores it, so it can never disagree with the
        payload it describes (``code_vectors/integrity.py``'s ``committed_count`` leg).
        """
        _require_mutation_schema(args)
        self._require_corpus("code", "vector/build-commit")
        fields = _Fields(args)
        scope = fields.text("scope", allowed=VECTOR_SCOPES)
        profile_key = fields.integer("profile_key", minimum=1)
        revision = fields.integer("revision", minimum=0)
        lease_token = fields.text("lease_token")
        checked_at = fields.text("checked_at")
        lease_expires_at = fields.text("lease_expires_at")
        payload: list[tuple[int, str]] = []
        for index, row in enumerate(fields.entries("rows", cap=COMMIT_ROW_LIMIT)):
            reader = _Fields(row, f"rows[{index}].")
            payload.append((
                reader.integer("id", minimum=1),
                json.dumps(reader.numbers("vector", cap=MAX_VECTOR_DIMENSIONS),
                           separators=(",", ":")),
            ))
        status: tuple[str, int, int] | None = None
        if args.get("file_status") is not None:
            if scope != "file":
                raise fields.deny("file_status", "absent on a line-scope commit", "present")
            reader = _Fields(args["file_status"], "file_status.")
            status = (reader.text("source_sha256", max_length=64),
                      reader.integer("token_count", minimum=0),
                      reader.integer("context_limit", minimum=1))
            if len(payload) != 1:
                raise fields.deny("rows", "exactly one row when file_status is present",
                                  len(payload))

        def apply() -> dict[str, Any]:
            self._expect(_MUT_BUILD_FENCE_SQL, (revision, lease_token), "build_fence",
                         expected_revision=revision)
            for owner_id, vector_json in payload:
                self.conn.execute(_MUT_PAYLOAD_UPSERT_SQL[scope],
                                  (profile_key, owner_id, vector_json))
            if status is not None:
                source_sha256, token_count, context_limit = status
                self.conn.execute(_MUT_FILE_STATUS_SQL, (
                    profile_key, payload[0][0], source_sha256, token_count, context_limit,
                    "ready", None, checked_at))
            self.conn.execute(_MUT_COMMITTED_SQL[scope], (profile_key, checked_at, profile_key))
            self.conn.execute(_MUT_HEARTBEAT_SQL, (checked_at, lease_expires_at, checked_at))
            return {"committed": len(payload)}

        return self._transaction(apply)

    def _build_rollback(self, args: dict[str, Any]) -> dict[str, Any]:
        """Undo a fenced commit whose inventory moved underneath it, and interrupt the build.

        The id set is a bounded typed field and the placeholder run comes from its validated LENGTH,
        which is what lets one statement replace the per-id DELETE loop the caller used to emit to
        stay inside D-02's constant-template rule.
        """
        _require_mutation_schema(args)
        self._require_corpus("code", "vector/build-rollback")
        fields = _Fields(args)
        scope = fields.text("scope", allowed=VECTOR_SCOPES)
        profile_key = fields.integer("profile_key", minimum=1)
        checked_at = fields.text("checked_at")
        error_code = fields.text("error_code", max_length=128)
        ids = fields.id_list("ids")
        drop_status = fields.flag("drop_file_status")
        if drop_status and scope != "file":
            raise fields.deny("drop_file_status", "false on a line-scope rollback", True)
        run = _placeholders(ids)

        def apply() -> dict[str, Any]:
            self.conn.execute(_MUT_DELETE_BY_OWNER_SQL[scope].format(run=run),
                              (profile_key, *ids))
            if drop_status:
                self.conn.execute(_MUT_DELETE_STATUS_BY_FILE_SQL.format(run=run),
                                  (profile_key, *ids))
            self.conn.execute(_MUT_COMMITTED_BARE_SQL[scope], (profile_key, profile_key))
            self.conn.execute(_MUT_INTERRUPT_SQL, (error_code, checked_at))
            return {"removed": len(ids)}

        return self._transaction(apply)

    def _file_status_write(self, args: dict[str, Any]) -> dict[str, Any]:
        """Record one file's vector eligibility: ineligible, blocked, or failed with its reason."""
        _require_mutation_schema(args)
        self._require_corpus("code", "vector/file-status-write")
        fields = _Fields(args)
        row = (
            fields.integer("profile_key", minimum=1),
            fields.integer("file_id", minimum=1),
            fields.text("source_sha256", max_length=64),
            fields.integer("token_count", minimum=0),
            fields.integer("context_limit", minimum=1),
            fields.text("state", allowed=FILE_STATUS_STATES),
            fields.optional_text("reason_code", max_length=128),
            fields.text("checked_at"),
        )

        def apply() -> None:
            self.conn.execute(_MUT_FILE_STATUS_SQL, row)

        return self._transaction(apply)

    def _build_expectations(self, args: dict[str, Any]) -> dict[str, Any]:
        """Restamp both profiles' whole-corpus expectations after an unbounded generation pass."""
        _require_mutation_schema(args)
        self._require_corpus("code", "vector/build-expectations")
        fields = _Fields(args)
        file_key = fields.integer("file_profile_key", minimum=1)
        line_key = fields.integer("line_profile_key", minimum=1)
        line_expected = fields.integer("line_expected_vector_count", minimum=0)
        checked_at = fields.text("checked_at")

        def apply() -> None:
            self.conn.execute(_MUT_FILE_EXPECTED_FROM_STATUS_SQL,
                              (file_key, checked_at, file_key))
            self.conn.execute(_MUT_PROFILE_EXPECTED_SQL["line"],
                              (line_expected, checked_at, line_key))

        return self._transaction(apply)

    def _calibration_sample(self, args: dict[str, Any]) -> dict[str, Any]:
        """Fold one run's observed vector count and page growth into the local calibration row."""
        _require_mutation_schema(args)
        self._require_corpus("code", "vector/calibration-sample")
        fields = _Fields(args)
        row = (
            fields.integer("vector_count", minimum=0),
            fields.integer("allocated_growth", minimum=0),
            fields.text("checked_at"),
            fields.text("storage_layout_id"),
        )

        def apply() -> None:
            self.conn.execute(_MUT_CALIBRATION_SAMPLE_SQL, row)

        return self._transaction(apply)

    def _build_prepare(self, args: dict[str, Any]) -> dict[str, Any]:
        """Claim the build: profiles, calibration, capacity projection, expectations, and the lease.

        Every precondition the caller read outside this transaction is restated here as a typed
        field and tested inside it — the control state it saw, and for each profile either the exact
        identity it found or the fact that the key and id it is about to claim are still free. A lost
        race therefore fails the whole batch closed rather than overwriting another build's profile.
        """
        _require_mutation_schema(args)
        self._require_corpus("code", "vector/build-prepare")
        fields = _Fields(args)
        checked_at = fields.text("checked_at")
        inventory_revision = fields.integer("inventory_revision", minimum=0)
        lease_token = fields.text("lease_token")
        lease_expires_at = fields.text("lease_expires_at")
        expect_state = fields.optional_text("expect_control_state", allowed=BUILD_CONTROL_STATES)
        calibration = fields.row("calibration", _CALIBRATION_FIELDS)
        projection = fields.row("projection", _PROJECTION_FIELDS)
        plans: list[dict[str, Any]] = []
        keys: dict[str, int] = {}
        for index, entry in enumerate(fields.entries("profiles", cap=2)):
            reader = _Fields(entry, f"profiles[{index}].")
            plan = {
                "scope": reader.text("scope", allowed=VECTOR_SCOPES),
                "profile_key": reader.integer("profile_key", minimum=1),
                "profile_id": reader.text("profile_id"),
                "profile_sha256": reader.text("profile_sha256", max_length=64),
                "mode": reader.text("mode", allowed=frozenset({"existing", "new"})),
                "expected_vector_count": reader.integer("expected_vector_count", minimum=0),
                "reset_failed": reader.flag("reset_failed"),
                "expect_state": reader.optional_text("expect_state", allowed=PROFILE_STATES),
            }
            if plan["mode"] == "existing" and plan["expect_state"] is None:
                raise reader.deny("expect_state", "the state the profile row was read at", None)
            if plan["mode"] == "new":
                plan["columns"] = [reader.text(name) if kind == "text" else reader.integer(name)
                                   for name, kind in _NEW_PROFILE_FIELDS]
            plans.append(plan)
            keys[plan["scope"]] = plan["profile_key"]
        if sorted(keys) != ["file", "line"]:
            raise fields.deny("profiles", "one entry for each of file and line", sorted(keys))

        def apply() -> None:
            if expect_state is None:
                self._expect(_MUT_CONTROL_PRESENT_SQL, (), "build_control_absent", rows=0)
            else:
                self._expect(_MUT_CONTROL_STATE_SQL, (expect_state,), "build_control_state",
                             expected_state=expect_state)
            for plan in plans:
                scope, key = plan["scope"], plan["profile_key"]
                if plan["mode"] == "existing":
                    self._expect(
                        _MUT_PROFILE_HASH_SQL[scope],
                        (key, plan["profile_id"], plan["profile_sha256"], plan["expect_state"]),
                        "profile_identity", scope=scope, profile_key=key)
                    if plan["reset_failed"]:
                        self.conn.execute(_MUT_PROFILE_UNFAIL_SQL[scope], (checked_at, key))
                else:
                    self._expect(_MUT_PROFILE_KEY_FREE_SQL[scope], (key, plan["profile_id"]),
                                 "profile_key_free", rows=0, scope=scope, profile_key=key)
                    self.conn.execute(_MUT_PROFILE_INSERT_SQL[scope], (
                        key, plan["profile_id"], *plan["columns"], plan["profile_sha256"],
                        checked_at, checked_at))
            layout = calibration[0]
            self.conn.execute(_MUT_CALIBRATION_SQL, (
                *calibration[:7], layout, layout, layout, *calibration[7:]))
            self.conn.execute(_MUT_PROJECTION_SQL, tuple(projection))
            for plan in plans:
                self.conn.execute(_MUT_PROFILE_EXPECTED_SQL[plan["scope"]], (
                    plan["expected_vector_count"], checked_at, plan["profile_key"]))
            self.conn.execute(_MUT_BUILD_CONTROL_CLAIM_SQL, (
                keys["file"], keys["line"], inventory_revision, lease_token, checked_at,
                checked_at, lease_expires_at, checked_at))

        return self._transaction(apply)

    def _build_transition(self, args: dict[str, Any]) -> dict[str, Any]:
        """Move the build-control singleton to interrupted, failed, or cleaning.

        ``cleaning`` carries its precondition in the statement's own WHERE rather than as a denial,
        exactly as the write it replaces did: a promotion that already moved on is not an error to
        report, it is a transition that no longer applies.
        """
        _require_mutation_schema(args)
        self._require_corpus("code", "vector/build-transition")
        fields = _Fields(args)
        target = fields.text("to", allowed=BUILD_TRANSITIONS)
        checked_at = fields.text("checked_at")
        error_code = fields.optional_text("error_code", max_length=128)
        fail_candidates = fields.flag("fail_candidate_profiles")
        if target in ("interrupted", "failed") and error_code is None:
            raise fields.deny("error_code", f"the code recorded with the {target} state", None)

        def apply() -> dict[str, Any]:
            if target == "cleaning":
                cursor = self.conn.execute(_MUT_CLEANING_SQL, (checked_at, checked_at))
                return {"rows": getattr(cursor, "rowcount", 0)}
            if fail_candidates:
                for scope in ("file", "line"):
                    self.conn.execute(_MUT_FAIL_CANDIDATE_SQL[scope], (error_code, checked_at))
            statement = _MUT_INTERRUPT_SQL if target == "interrupted" else _MUT_FAILED_SQL
            cursor = self.conn.execute(statement, (error_code, checked_at))
            return {"rows": getattr(cursor, "rowcount", 0)}

        return self._transaction(apply)

    def _profile_validate(self, args: dict[str, Any]) -> dict[str, Any]:
        """Prove BOTH scopes' payload coverage, then stamp validation and move the build control.

        Every scope is proven before any scope is written, and the proof rides inside the transaction
        that writes: validating and writing per scope in one pass left a file profile marked ready
        while the line scope failed, and that half-validated profile fails the whole-database
        integrity scan.
        """
        _require_mutation_schema(args)
        self._require_corpus("code", "vector/profile-validate")
        fields = _Fields(args)
        mode = fields.text("mode", allowed=PROFILE_VALIDATE_MODES)
        revision = fields.integer("revision", minimum=0)
        checked_at = fields.text("checked_at")
        lease_expires_at = fields.optional_text("lease_expires_at")
        scopes: list[tuple[str, int, str | None]] = []
        for index, entry in enumerate(fields.entries("scopes", cap=2)):
            reader = _Fields(entry, f"scopes[{index}].")
            scope = reader.text("scope", allowed=VECTOR_SCOPES)
            key = reader.integer("profile_key", minimum=1)
            digest = reader.optional_text("profile_sha256", max_length=64)
            if mode == "candidate" and digest is None:
                raise reader.deny("profile_sha256", "the hash the coverage read was taken at", None)
            scopes.append((scope, key, digest))
        if sorted(scope for scope, _key, _digest in scopes) != ["file", "line"]:
            raise fields.deny("scopes", "one entry for each of file and line", len(scopes))
        if mode == "candidate" and lease_expires_at is None:
            raise fields.deny("lease_expires_at", "the renewed lease expiry", None)

        def apply() -> None:
            for scope, key, digest in scopes:
                if mode == "active":
                    self._expect(_MUT_PROFILE_COVERAGE_SQL[scope], (key, key), "profile_coverage",
                                 scope=scope, profile_key=key)
                else:
                    self._expect(_MUT_PROFILE_CANDIDATE_SQL[scope], (key, digest, key),
                                 "profile_coverage", scope=scope, profile_key=key)
            for scope, key, _digest in scopes:
                statement = (_MUT_PROFILE_VALIDATED_SQL if mode == "active"
                             else _MUT_PROFILE_READY_SQL)[scope]
                self.conn.execute(statement, (key, revision, checked_at, checked_at, key))
            if mode == "active":
                self.conn.execute(_MUT_IDLE_SQL, (checked_at,))
            else:
                self.conn.execute(_MUT_AWAITING_SQL,
                                  (checked_at, lease_expires_at, checked_at))

        return self._transaction(apply)

    def _promote(self, args: dict[str, Any]) -> dict[str, Any]:
        """The three legs of an owner-gated promotion: activate, restore after a failed smoke, clean.

        Both scopes flip in ONE transaction. Activating them as separate autocommitting statements
        left an interrupted promotion with one scope active and the other not, which is the
        ``active_scope_pair`` violation of the K1 profile-payload invariant.
        """
        _require_mutation_schema(args)
        self._require_corpus("code", "vector/promote")
        fields = _Fields(args)
        mode = fields.text("mode", allowed=PROMOTE_MODES)
        checked_at = fields.text("checked_at")
        recovering = fields.flag("recovering")
        expect_state = fields.optional_text("expect_control_state", allowed=BUILD_CONTROL_STATES)
        candidate_state = fields.optional_text("candidate_state", allowed=PROFILE_STATES)
        previous_state = fields.optional_text("previous_state", allowed=PROFILE_STATES)
        failure_code = fields.optional_text("failure_code", max_length=128)
        scopes: list[tuple[str, int | None, int | None]] = []
        for index, entry in enumerate(fields.entries("scopes", cap=2)):
            reader = _Fields(entry, f"scopes[{index}].")
            scopes.append((
                reader.text("scope", allowed=VECTOR_SCOPES),
                reader.optional_integer("candidate_key", minimum=1),
                reader.optional_integer("previous_key", minimum=1),
            ))
        if sorted(scope for scope, _c, _p in scopes) != ["file", "line"]:
            raise fields.deny("scopes", "one entry for each of file and line", len(scopes))
        if mode == "activate" and (expect_state is None or candidate_state is None
                                   or previous_state is None):
            raise fields.deny("expect_control_state", "the promotion states read before the batch",
                              expect_state)
        if mode == "restore" and failure_code is None:
            raise fields.deny("failure_code", "the code recorded on the failed candidate", None)

        def activate() -> None:
            self._expect(_MUT_CONTROL_STATE_SQL, (expect_state,), "build_control_state",
                         expected_state=expect_state)
            for scope, candidate_key, previous_key in scopes:
                self._expect(_MUT_PROFILE_STATE_SQL[scope], (candidate_key, candidate_state),
                             "candidate_profile_state", scope=scope, profile_key=candidate_key)
                if previous_key is None:
                    self._expect(_MUT_PROFILE_STATE_ABSENT_SQL[scope], (previous_state,),
                                 "previous_profile_absent", rows=0, scope=scope)
                else:
                    self._expect(_MUT_PROFILE_STATE_SQL[scope], (previous_key, previous_state),
                                 "previous_profile_state", scope=scope, profile_key=previous_key)
            if not recovering:
                for scope, candidate_key, previous_key in scopes:
                    # Demote before promote, in this order: a UNIQUE partial index admits one
                    # active profile per scope (``code_vectors/shard_schema.py``).
                    if previous_key is not None:
                        self.conn.execute(_MUT_DEMOTE_SQL[scope], (checked_at, previous_key))
                    self.conn.execute(_MUT_ACTIVATE_SQL[scope],
                                      (checked_at, checked_at, candidate_key))
            self.conn.execute(_MUT_SMOKE_SQL, (checked_at, checked_at))

        def restore() -> None:
            for scope, candidate_key, previous_key in scopes:
                self.conn.execute(_MUT_SMOKE_FAILED_SQL[scope],
                                  (failure_code, checked_at, candidate_key))
                if previous_key is not None:
                    self.conn.execute(_MUT_RESTORE_ACTIVE_SQL[scope], (checked_at, previous_key))
            self.conn.execute(_MUT_FAILED_SQL, (failure_code, checked_at))

        def cleanup() -> None:
            for scope, _candidate_key, previous_key in scopes:
                if previous_key is None:
                    continue
                self.conn.execute(_MUT_PRUNE_PAYLOAD_SQL[scope], (previous_key,))
                if scope == "file":
                    self.conn.execute(_MUT_PRUNE_STATUS_SQL, (previous_key,))
                self.conn.execute(_MUT_RETIRE_SQL[scope],
                                  (checked_at, checked_at, checked_at, previous_key))
            self.conn.execute(_MUT_IDLE_SQL, (checked_at,))

        return self._transaction({"activate": activate, "restore": restore,
                                  "cleanup": cleanup}[mode])

    def _maintenance_apply(self, args: dict[str, Any]) -> dict[str, Any]:
        """One bounded chunk of the audit's opportunistic invalidation, as one transaction."""
        _require_mutation_schema(args)
        self._require_corpus("code", "vector/maintenance-apply")
        fields = _Fields(args)
        checked_at = fields.text("checked_at")
        line_ids = fields.id_list("removed_line_ids", allow_empty=True)
        file_ids = fields.id_list("invalidated_file_ids", allow_empty=True)
        interrupt = fields.flag("interrupt")

        def apply() -> dict[str, Any]:
            statements = 0
            if line_ids:
                run = _placeholders(line_ids)
                for storage in ("float32", "float64"):
                    self.conn.execute(
                        _MUT_SWEEP_DELETE_SQL[("line_payload", storage)].format(run=run), line_ids)
                    statements += 1
            if file_ids:
                run = _placeholders(file_ids)
                for storage in ("float32", "float64"):
                    self.conn.execute(
                        _MUT_SWEEP_DELETE_SQL[("file_payload", storage)].format(run=run), file_ids)
                    statements += 1
                self.conn.execute(
                    _MUT_SWEEP_DELETE_SQL[("file_status", None)].format(run=run), file_ids)
                statements += 1
            if interrupt:
                self.conn.execute(_MUT_MAINTENANCE_INTERRUPT_SQL, (checked_at,))
                statements += 1
            return {"statements": statements}

        return self._transaction(apply)

    def _profile_counts(self, args: dict[str, Any]) -> dict[str, Any]:
        """Restamp profile counts from control-derived expectations, as ONE transaction.

        The last unbatched compound shard write in the repository was this one: two UPDATE shapes
        issued statement by statement on an autocommit connection, so a crash part-way left some
        profiles restamped and the rest not.
        """
        _require_mutation_schema(args)
        self._require_corpus("code", "vector/profile-counts")
        fields = _Fields(args)
        checked_at = fields.text("checked_at")
        updates: list[tuple[str, int, int, int | None]] = []
        for index, entry in enumerate(fields.entries("updates", cap=PROFILE_UPDATE_LIMIT,
                                                     allow_empty=True)):
            reader = _Fields(entry, f"updates[{index}].")
            updates.append((
                reader.text("scope", allowed=VECTOR_SCOPES),
                reader.integer("profile_key", minimum=1),
                reader.integer("committed_vector_count", minimum=0),
                reader.optional_integer("expected_vector_count", minimum=0),
            ))

        def apply() -> dict[str, Any]:
            for scope, key, committed, expected in updates:
                if expected is None:
                    self.conn.execute(_MUT_PROFILE_COUNTS_SQL[scope],
                                      (committed, checked_at, key))
                else:
                    self.conn.execute(_MUT_PROFILE_BOTH_COUNTS_SQL[scope],
                                      (expected, committed, checked_at, key))
            return {"updated": len(updates)}

        return self._transaction(apply)

    def _converge(self, args: dict[str, Any]) -> dict[str, Any]:
        """One bounded batch of the convergence sweep, optionally carrying its guarded watermark.

        The watermark advance rides the FINAL batch behind an equality precondition on the value the
        sweep started from, so a crash between batches costs a re-sweep and never a lost
        invalidation or a duplicated effect.
        """
        _require_mutation_schema(args)
        self._require_corpus("code", "vector/converge")
        fields = _Fields(args)
        checked_at = fields.text("checked_at")
        interrupt_revision = fields.optional_integer("interrupt_revision", minimum=0)
        resync = fields.flag("resync_committed")
        expect_applied = fields.optional_integer("expect_applied_revision", minimum=0)
        advance_to = fields.optional_integer("advance_to", minimum=0)
        if (expect_applied is None) != (advance_to is None):
            raise fields.deny("advance_to", "paired with expect_applied_revision", advance_to)
        deletes: list[tuple[str, str | None, list[int]]] = []
        for index, entry in enumerate(fields.entries("deletes", cap=PROFILE_UPDATE_LIMIT,
                                                     allow_empty=True)):
            reader = _Fields(entry, f"deletes[{index}].")
            kind = reader.text("kind", allowed=CONVERGE_DELETES)
            storage = reader.optional_text("storage", allowed=frozenset(STORAGE_SUFFIX))
            if kind != "file_status" and storage is None:
                raise reader.deny("storage", "the payload storage type", None)
            deletes.append((kind, storage, reader.id_list("ids")))

        def apply() -> dict[str, Any]:
            for kind, storage, ids in deletes:
                run = _placeholders(ids)
                template = (_MUT_STRAY_PAYLOAD_SQL[storage] if kind == "stray_file_payload"
                            else _MUT_SWEEP_DELETE_SQL[(kind, storage)])
                self.conn.execute(template.format(run=run), ids)
            if interrupt_revision is not None:
                self.conn.execute(_MUT_FENCED_INTERRUPT_SQL, (checked_at, interrupt_revision))
            if resync:
                for statement, storage in _MUT_COMMITTED_RESYNC_SQL:
                    self.conn.execute(statement, (checked_at, storage))
            if advance_to is not None:
                self._expect(_MUT_WATERMARK_UNMOVED_SQL, (expect_applied,), "watermark_unmoved",
                             expected_revision=expect_applied)
                self.conn.execute(_MUT_WATERMARK_ADVANCE_SQL, (advance_to, checked_at))
            return {"deletes": len(deletes)}

        return self._transaction(apply)

    def _evidence_prune(self, args: dict[str, Any]) -> dict[str, Any]:
        """Drop evidence index rows for whole embedding models, or for a bounded chunk-id set."""
        _require_mutation_schema(args)
        self._require_corpus("evidence", "vector/evidence-prune")
        fields = _Fields(args)
        models = (None if args.get("embedding_models") is None
                  else fields.text_list("embedding_models", cap=EVIDENCE_NAME_LIMIT))
        chunk_ids = (None if args.get("chunk_ids") is None
                     else fields.text_list("chunk_ids", cap=EVIDENCE_NAME_LIMIT))
        if (models is None) == (chunk_ids is None):
            raise fields.deny("embedding_models",
                              "exactly one of embedding_models or chunk_ids", "both or neither")

        def apply() -> dict[str, Any]:
            removed = 0
            if models is not None:
                for model in models:
                    cursor = self.conn.execute(_MUT_EVIDENCE_MODEL_DELETE_SQL, (model,))
                    removed += int(getattr(cursor, "rowcount", 0) or 0)
            else:
                cursor = self.conn.execute(
                    _MUT_EVIDENCE_CHUNK_DELETE_SQL.format(run=_placeholders(chunk_ids or [])),
                    chunk_ids)
                removed += int(getattr(cursor, "rowcount", 0) or 0)
            return {"deleted": removed}

        return self._transaction(apply)

    def _pragma(self, args: dict[str, Any]) -> dict[str, Any]:
        name = str(args.get("name") or "")
        if name not in SHARD_PRAGMAS:
            return _deny("DENIED_VECTOR_PRAGMA_UNKNOWN", name=name)
        row = self.conn.execute(f"PRAGMA {name}").fetchone()
        return {"status": "OK", "value": row[0] if row else None}

    def _snapshot(self, args: dict[str, Any]) -> dict[str, Any]:
        """Funnel-owned VERIFIED shard copy for K3 (ARC-054): the one process allowed to open this
        shard writes a standalone ``VACUUM INTO`` copy of it, under the dispatch lock that already
        serializes every other op, so no writer can tear the output.

        The destination is a bare name in the shard's own directory, never a path -- the same rule
        ``_swap``'s replacement obeys, and for the same reason: a token-holding client must not be
        able to make the funnel write anywhere on the machine. The caller moves the finished file
        wherever its backup lives.

        Writing under a staging name the FUNNEL mints buys two properties at once. The request never
        becomes SQL text: pyturso 0.6.1 accepts no bound parameter in ``VACUUM INTO`` -- it is a
        parse error -- so the funnel naming its own destination is the only construction that keeps
        the caller's name out of the statement. And the copy is integrity-checked BEFORE it is
        renamed into place, so the name the caller asked for never exists holding bytes nobody
        verified: K3 moves this file into a backup on the strength of its hash alone.
        """
        from .hashing import file_sha256

        _require_read_schema(args)
        name = _shard_file_name(args, "name", "DENIED_VECTOR_SNAPSHOT_NAME", self.shard_path.name)
        target = self.shard_path.parent / name
        if target.exists():
            return _deny("DENIED_VECTOR_SNAPSHOT_EXISTS", path=str(target))
        staging = self.shard_path.parent / (
            f"{self.shard_path.name}{STAGING_SUFFIX}{secrets.token_hex(8)}")
        # Turso requires a string literal here rather than a bound parameter, and there is no
        # escaping to fall back on. Measured under 0.6.1: ``VACUUM INTO 'o''quote.db'`` is accepted
        # and writes a file named ``o''quote.db`` — the doubling is never undone — while the
        # undoubled form ends the literal early and is a syntax error. An apostrophe anywhere in the
        # path is therefore inexpressible, and the honest answer is a coded refusal rather than a
        # copy written to a name this funnel would never look at.
        if "'" in str(staging):
            return _deny("DENIED_VECTOR_SNAPSHOT_PATH", path=str(self.shard_path.parent),
                         required_action="move the corpus to a path without an apostrophe: "
                                         "pyturso 0.6.1 cannot express one in VACUUM INTO")
        literal = str(staging)
        try:
            self.conn.execute(f"VACUUM INTO '{literal}'")
            refusal = _verify_shard_copy(staging)
            if refusal is None:
                # Measured on the staging file and returned unchanged: the bytes hashed here are the
                # bytes the rename publishes, because a rename moves a file rather than rewriting it.
                produced = {"status": "OK", "name": name, "bytes": staging.stat().st_size,
                            "sha256": file_sha256(staging)}
                os.rename(staging, target)
                return produced
        except Exception:
            _discard_shard_copy(staging)
            raise
        _discard_shard_copy(staging)
        return refusal

    def _swap(self, args: dict[str, Any]) -> dict[str, Any]:
        """Funnel-owned bulk-rebuild cutover (ARC-054): quiesce -> close -> replace -> reopen.

        The builder writes its replacement next to the shard (name only, same directory — never a
        path); a non-funnel rename over the open shard handle would violate exclusivity and fails
        on Windows outright. Validation is fail-closed: any pre-replace failure leaves the current
        shard serving. WAL sidecars are checkpointed and removed on both files before the replace
        so neither database can recover the other's log.

        Every outcome after the connection closes is a coded answer, because there is no state in
        which returning a generic error is useful here: a failed replace has rolled back and the old
        shard is serving; a failed reopen means this daemon no longer owns anything and must retire
        so a successor can. ``retired_pending`` counts the retired copies Windows would not let this
        process unlink -- the next funnel start sweeps them (``sweep_retired_shards``)."""
        import turso

        _require_mutation_schema(args)
        name = _shard_file_name(args, "replacement", "DENIED_VECTOR_SWAP_NAME",
                                self.shard_path.name)
        candidate = self.shard_path.parent / name
        if not candidate.is_file():
            return _deny("DENIED_VECTOR_SWAP_MISSING", path=str(candidate))
        try:
            probe = turso.connect(str(candidate), isolation_level=None)
            try:
                verdict = probe.execute("PRAGMA integrity_check").fetchone()
                ensure_shard_schema(probe, self.corpus_type)
                probe.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
            finally:
                probe.close()
            if not verdict or str(verdict[0]).lower() != "ok":
                return _deny("DENIED_VECTOR_SWAP_INTEGRITY", result=str(verdict))
        except Exception as error:
            return _deny("DENIED_VECTOR_SWAP_INVALID", error=str(error)[:300])
        self.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
        self.conn.close()
        retired = self.shard_path.parent / (
            f"{self.shard_path.name}{RETIRED_SUFFIX}{secrets.token_hex(4)}")
        replace_error: str | None = None
        try:
            self._replace_shard(candidate, retired)
        except OSError as error:
            replace_error = str(error)[:300]
        finally:
            # Reopened whether or not the replace worked: a rolled-back cutover must leave a funnel
            # that still serves the shard it never replaced.
            unusable = self._reopen_shard()
        if unusable is not None:
            return unusable
        if replace_error is not None:
            return _deny("DENIED_VECTOR_SWAP_REPLACE", error=replace_error,
                         required_action="the live shard was rolled back and is serving; retry the "
                                         "swap once whatever held the replacement has released it")
        residue = sweep_retired_shards(self.shard_path)
        return {"status": "OK", "swapped": True,
                "shard_bytes": self.shard_path.stat().st_size if self.shard_path.exists() else 0,
                "retired_pending": len(residue["pending"])}

    def _replace_shard(self, candidate: Path, retired: Path) -> None:
        """The rename cutover itself, with the live shard restored on ANY failure of the install.

        The rollback catches ``BaseException`` rather than ``OSError`` on purpose: between the two
        renames the shard PATH does not exist, so an interruption that skipped the rollback would
        leave the reopen to create a fresh empty shard beside a retired file holding the real data.
        It is conditional on the shard path being absent, because rename is atomic with respect to
        the name: a failure raised AFTER the install took effect must not undo it.

        A killed process runs neither the rollback nor anything else, which is what the swap journal
        is for: it is written before the first rename and removed only once the shard NAME holds a
        database again, so it survives exactly the states a later process cannot read off the
        directory.
        """
        for stale in (self.shard_path, candidate):
            for suffix in ("-wal", "-shm"):
                sidecar = stale.parent / (stale.name + suffix)
                if sidecar.exists():
                    sidecar.unlink()
        journal = _record_swap_intent(self.shard_path, retired, candidate)
        try:
            # pyturso 0.6.1 never releases a closed connection's Windows file handle, so an
            # in-place replace stays denied for the daemon's lifetime. The zombie handle FOLLOWS
            # the file object, not the name: rename the live shard away (frees the name), rename
            # the replacement in, then unlink the retired file (delete-pending until process exit).
            os.rename(self.shard_path, retired)
            try:
                os.rename(candidate, self.shard_path)
            except BaseException:
                if not self.shard_path.exists():
                    os.rename(retired, self.shard_path)
                raise
        finally:
            # A shard back under its own name means the cutover finished one way or the other, so
            # the intent is spent. An empty shard name is the one state worth recording.
            if self.shard_path.exists():
                _unlink_quietly(journal)

    def _reopen_shard(self) -> dict[str, Any] | None:
        """Reopen after the cutover, or retire this funnel with a coded terminal denial.

        ARC-054 ends the swap at "reopen"; a daemon that cannot complete it holds the corpus's
        lifetime lock while owning nothing. Setting ``stop_event`` is what releases that lock, and
        releasing it is what lets a successor open the shard — which is the only way one usable
        owner survives this failure.
        """
        import turso

        # A reopen must never CREATE the shard. When both cutover renames fail the shard NAME is
        # empty and the retired copy is the corpus; connecting here would fabricate an empty
        # database under the corpus's own name, and the next funnel start — seeing a shard present —
        # would delete that retired copy as litter. Retiring instead preserves both the journal and
        # the retired file, which is what the successor recovers from.
        if not self.shard_path.exists():
            return self._retire("the cutover left the shard name empty; the retired copy holds the "
                                "corpus and the next start restores it")
        try:
            self.conn = turso.connect(str(self.shard_path), isolation_level=None)
            ensure_shard_schema(self.conn, self.corpus_type)
        except Exception as error:
            return self._retire(str(error)[:300])
        return None

    def _retire(self, error: str) -> dict[str, Any]:
        """Answer every later operation with one coded denial, and release the lifetime lock.

        ``stop_event`` is the release, and releasing is the only thing that lets a successor open
        the shard — which is how "preserve one usable owner" survives a funnel that owns nothing.
        """
        self.unusable = _deny(
            "DENIED_VECTOR_SHARD_UNUSABLE",
            corpus_id=self.corpus_id,
            error=error,
            required_action="this funnel is retiring; retry the operation, which starts a "
                            "successor that opens the shard",
        )
        self.stop_event.set()
        return self.unusable


def _write_owner_only(path: Path, text: str) -> None:
    """Publish ``text`` at ``path`` readable only by the owner (P-06c).

    POSIX applies the mode through ``os.open`` at creation rather than a later ``chmod``: the token
    written here authenticates every funnel op, the loopback TCP fallback has no peer-uid check to
    contain it, and a create-then-harden sequence leaves the secret umask-readable for the window
    in between. ``O_EXCL`` over a prior unlink is what keeps the mode load-bearing — ``os.open``
    honours the mode argument only when it creates the file, so a stale token left by a hard-killed
    funnel would otherwise donate its own wider mode to the successor.

    Windows has no mode bits; the file inherits the runtime directory's ACL under the gitignored
    ``AI/work`` tree, the same reliance the engine's endpoint file documents at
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

    The token itself never appears here — only its SHA-256 — so the identity file stays readable
    evidence while the secret stays in the owner-only token file.

    ``start_id`` is the label whoever launched this funnel handed it, echoed back so that launcher —
    and only that launcher — can recognise the daemon as its own. It is deliberately NOT the pid: a
    Windows venv ``python.exe`` is a launcher stub that runs the real interpreter as a further
    process, so the pid a spawner observes is not the pid that ends up holding the shard, and the
    same is true of any POSIX double-fork. It is not a credential either — the owner-only token still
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
        # litter — at the one boundary where that copy is the corpus's only database. This is also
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
            # workspace) means nobody can reach this funnel again — exit immediately.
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
