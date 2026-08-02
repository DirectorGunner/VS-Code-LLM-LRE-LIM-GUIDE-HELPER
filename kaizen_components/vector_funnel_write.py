"""Typed vector-funnel mutation constants, validators, and fixed SQL shapes."""

from __future__ import annotations

from typing import Any

from .denials import KaizenDenied
from .vector_funnel_read import STORAGE_SUFFIX

# --- typed mutation surface (ARC-064) ------------------------------------------------------------
#
# The write half of the typed surface. Each operation below is exact: the caller names WHAT IT IS
# DOING and hands over typed fields, and this module owns every statement, every identifier, and the
# transaction boundary. A PRECONDITION is a typed field too Ã¢â‚¬â€ an expected control state, an expected
# profile hash, an expected watermark, an expected free profile key Ã¢â‚¬â€ and the funnel builds the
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
    (scope, storage): f"DELETE FROM code_vector_{scope}_{suffix} WHERE profile_key=?"
    for scope in ("file", "line")
    for storage, suffix in STORAGE_SUFFIX.items()
}
_MUT_PROFILE_STORAGE_SQL = {
    scope: f"SELECT storage_type FROM code_vector_{scope}_profiles WHERE profile_key=?"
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
# ``{run}`` is filled with a placeholder run built from a VALIDATED list's LENGTH Ã¢â‚¬â€ never from its
# data Ã¢â‚¬â€ which is the same discipline the typed reads apply (``_file_status_page``).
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
_MUT_EVIDENCE_MODEL_DELETE_SQL = "DELETE FROM chunk_embeddings WHERE embedding_model=? AND is_test=0"
_MUT_EVIDENCE_CHUNK_DELETE_SQL = "DELETE FROM chunk_embeddings WHERE is_test=0 AND chunk_id IN ({run})"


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
