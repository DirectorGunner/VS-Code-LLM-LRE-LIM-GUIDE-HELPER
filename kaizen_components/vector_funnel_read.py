"""Typed vector-funnel protocol constants, validators, and fixed SQL shapes."""

from __future__ import annotations

from typing import Any

from .code_vectors.shard_schema import encode_blob
from .denials import KaizenDenied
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
# 2 Ã¢â‚¬â€ plan task 6.3 removed ``vector/exec``, ``vector/table-read`` and ``vector/table-write``. A
#     client built for 1 believes the funnel accepts SQL text, a free-form filter clause and a
#     caller-chosen table; ARC-064 forbids all three and forbids retaining a compatibility path for
#     them, so such a client is refused outright rather than told its operation name is unknown.
# 3 Ã¢â‚¬â€ the destructive ``vector/purge-test`` operation was retired; retained test rows use typed
#     append/read operations and cannot be updated or deleted.
FUNNEL_PROTOCOL = 3
_IDENTITY_MAX_BYTES = 4096

# The two ops that answer a request carrying no protocol version, and nothing else does. ``ping`` is
# how a client DISCOVERS the version Ã¢â‚¬â€ its reply carries the number, and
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


def _configure_connection_temp(conn: Any) -> None:
    """Keep SQLite temporary work connection-local instead of mutating parent temp variables."""
    conn.execute("PRAGMA temp_store=MEMORY")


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
# number is denied Ã¢â‚¬â€ never served on a default, because a silent fallback is precisely the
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
# condition it meets Ã¢â‚¬â€ dropping either half would change which violations are counted.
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
# rather than a statement because a vector function is exactly what must not travel as SQL text Ã¢â‚¬â€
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
               required: bool = False, max_length: int | None = None) -> str | None:
    value = args.get(name)
    if value is None:
        if required:
            raise _read_field(name, "text", None)
        return None
    if not isinstance(value, str):
        raise _read_field(name, "text", value)
    if max_length is not None and len(value) > max_length:
        raise _read_field(name, f"text of at most {max_length} characters", len(value))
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

