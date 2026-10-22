"""Code-vector model-profile, build-lease, capacity, validation, and promotion lifecycle."""

from __future__ import annotations

from kaizen_components.language_text import word
from kaizen_components import message_display as display
from kaizen_components.denial_display import attach_denial

from collections.abc import Callable
import hashlib
import json
import re
import shutil
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .capacity import (
    BASELINE_ALLOCATED_PAGE_BYTES,
    BASELINE_PEAK_TRANSIENT_BYTES,
    BASELINE_SAMPLE_VECTORS,
    CALIBRATION_VERSION,
    DEFAULT_LAYOUT,
    RAW_BYTES_PER_VECTOR,
    capacity_projection,
)
from .model_runtime import (
    ATTENTION_IMPLEMENTATION,
    MODEL_CONTEXT_LIMIT,
    embedding_dimensions,
    model_id,
    model_revision,
    model_slug,
)
from . import status_projection
from .. import vector_store, vector_store_maintenance
from ..db import read_retry, write_tx
from ..denials import KaizenDenied
from ..paths import DB_PATH


def _build_denial(code, fields, *, exit_code, reason=None):
    """Keep wire fields canonical and carry only explicitly owned human guidance."""
    canonical = {name: value.canonical if isinstance(value, display.Message) else value
                 for name, value in fields.items()}
    return attach_denial(KaizenDenied(code, canonical, exit_code=exit_code),
                         reason=fields.get('reason') if reason is None else reason,
                         required_action=fields.get('required_action'))


def _original_action(message, canonical):
    """Retain the exact wire action while the human recipe names the admitted command."""
    return display.Message(message.key, message.captures, canonical)


def _audit_command():
    return display.text('core.manage.vector_build.command',
                        family=display.capture(display.text('family.verify')),
                        area=display.capture(display.text('area.audit')),
                        verb=display.capture(display.text('verb.lint')))


def _rebuild_command():
    return display.text('core.manage.vector_build.command',
                        family=display.capture(display.text('family.manage')),
                        area=display.capture(display.text('area.vector')),
                        verb=display.capture(display.text('verb.rebuild')))


def validate_model_revision(revision: str) -> str:
    """Require an exact immutable Hugging Face snapshot identity."""

    if not re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", revision):
        raise _build_denial(
            "DENIED_CODE_VECTOR_MODEL_REVISION",
            {"required_action": display.text('core.manage.vector_build.revision.exact')},
            exit_code=2,
        )
    return revision


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _sha(value: object) -> str:
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def _guarded(operation: Any, *, code: str, details: dict[str, object]) -> Any:
    """Run one typed mutation, translating a failed in-transaction precondition to a domain denial.

    A failed precondition means the shard state the caller read moved before the transaction could
    commit; the funnel rolled the whole transaction back, so NOTHING was written. Each caller names
    the denial that describes the precondition it was carrying, so the operator sees its own
    vocabulary rather than the transport's. This remap is the only thing keeping
    ``DENIED_VECTOR_PRECONDITION`` off an operator's screen, and it is why every typed mutation with
    a precondition is invoked through here.
    """
    try:
        return operation()
    except KaizenDenied as denied:
        if denied.code != "DENIED_VECTOR_PRECONDITION":
            raise
        raise _build_denial(code, details, exit_code=2) from denied


def _profile_spec(scope: str, revision: str) -> dict[str, object]:
    context = "whole-file-lf-v1" if scope == "file" else "python-top-level-or-whole-file-lf-v1"
    dimensions = embedding_dimensions()
    config = {
        "attention_implementation": ATTENTION_IMPLEMENTATION,
        "checkpoint_precision": "native-model-config",
        "document_mode": True,
        "dimensions": dimensions,
        "max_tokens": MODEL_CONTEXT_LIMIT,
        "normalize_embeddings": True,
        "normalization_precision": "float32",
        "offload": "none",
        "output_precision": "float32",
        "pooling": "model-defined-last-token",
        "quantization": "none",
        "storage_precision": "float32",
        "tokenizer": "model-bundled",
        "trust_remote_code": False,
        "input_unit_policy": context,
        "source_newlines": "lf",
        "source_final_terminator": "preserve" if scope == "file" else "exclude",
        "use_cache": False,
    }
    identity = {
        "scope": scope,
        "generator_id": model_id("embedding"),
        "generator_revision": revision,
        "dimensions": dimensions,
        "storage_type": "float32",
        "context_policy": context,
        "distance_metric": "cosine",
        "generator_config": config,
    }
    return {
        **identity,
        "profile_id": (
            f"{model_slug('embedding')}-{scope}-cudnn-native-f32-{dimensions}-{revision}-v2"
        ),
        "generator_config_json": _canonical(config),
        "profile_sha256": _sha(identity),
    }


# The identity columns a new or re-stamped profile row carries, in the funnel's declared order.
_PROFILE_COLUMNS = (
    "generator_id", "generator_revision", "dimensions", "storage_type", "context_policy",
    "distance_metric", "generator_config_json",
)


def _profile_plan(scope: str, revision: str) -> tuple[int, dict[str, object], dict[str, Any], int]:
    """Read one scope's profile and return its key, spec, typed build-prepare plan, and payload rows.

    The read happens outside the caller's transaction, so every plan carries the precondition that
    re-states exactly what was read: an existing profile is pinned by key, id, hash, and state; a new
    one claims a key the funnel proves is still free. ``profile_key`` is the table's PRIMARY KEY and
    ``profile_id`` carries a UNIQUE index (``shard_schema.py``), so even a lost race fails the whole
    transaction closed rather than overwriting another build's profile.

    Nothing here is SQL. The plan is a typed field map that ``vector/build-prepare`` validates and
    turns into its own statements; ``expected_vector_count`` is filled in by the caller,
    which is the only place that knows the whole-corpus expectation.

    One typed ``vector/profile-read`` answers all three facts the plan needs (the row, the next
    free key, and the payload count the capacity projection consumes), so the plan cannot be built
    from reads that disagree with each other.

    A stored profile whose hash differs from the computed one is re-stamped with the new identity
    when it holds no payload rows and is not active, so an empty profile follows the generator
    configuration instead of stranding every build; one that served, or holds payload, keeps its
    identity and the build is refused.
    """
    spec = _profile_spec(scope, revision)
    answer = vector_store.profile_read(
        "code-vectors", scope=scope, profile_id=str(spec["profile_id"]))
    rows = answer["profiles"]
    plan: dict[str, Any] = {
        "scope": scope,
        "profile_id": spec["profile_id"],
        "profile_sha256": spec["profile_sha256"],
    }
    if rows:
        row = rows[0]
        profile_key, state = int(row["profile_key"]), str(row["state"])
        payload_rows = int(row["payload_rows"])
        plan.update({"profile_key": profile_key, "mode": "existing", "expect_state": state,
                     "reset_failed": state == "failed"})
        if row["profile_sha256"] != spec["profile_sha256"]:
            if payload_rows or state == "active":
                raise _build_denial(
                    "DENIED_CODE_VECTOR_PROFILE_IDENTITY_DRIFT",
                    {
                        "profile_id": spec["profile_id"],
                        "payload_rows": payload_rows,
                        "state": state,
                        "required_action": display.text('core.manage.vector_build.profile.identity'),
                    },
                    exit_code=2,
                )
            # An empty, inactive profile takes the new identity: the funnel re-stamps the row inside
            # the transaction that claims the build, against the hash and state read here.
            plan.update({"mode": "restamp", "expect_sha256": str(row["profile_sha256"])})
            plan.update({name: spec[name] for name in _PROFILE_COLUMNS})
        if state == "failed":
            state = "building"
        return profile_key, {**spec, "state": state}, plan, payload_rows
    # A profile that does not exist yet holds no payload, so its committed count is zero without a
    # read: the key below is claimed, not found.
    profile_key = int(answer["next_profile_key"])
    plan.update({"profile_key": profile_key, "mode": "new", "reset_failed": False})
    plan.update({name: spec[name] for name in _PROFILE_COLUMNS})
    return profile_key, {**spec, "state": "building"}, plan, 0


def prepare_vector_build(
    *,
    workspace: Path,
    revision: str | None = None,
    confirmed_projection: str | None = None,
    existing_lease_token: str | None = None,
    path_prefix: str | None = None,
    max_files: int | None = None,
) -> dict[str, Any]:
    """Create/resume the default profiles, lease, and selected capacity projection.

    Scoped estimates conservatively omit payload reuse credit because global counts cannot prove
    which selected files are already embedded. Profile expectations remain whole-corpus."""

    revision = validate_model_revision(revision or model_revision("embedding"))
    if BASELINE_ALLOCATED_PAGE_BYTES <= 0:
        raise KaizenDenied(
            "DENIED_CODE_VECTOR_STORAGE_BASELINE_UNSET",
            {"required_action": word('runtime.code_vectors.required_action.restore_approved_shipped_vector')},
            exit_code=2,
        )
    checked_at = _now()
    from .capacity import eligible_counts
    from ..vector_registry import VECTORS_ROOT

    VECTORS_ROOT.mkdir(parents=True, exist_ok=True)
    available = int(shutil.disk_usage(VECTORS_ROOT).free)
    new_lease_token = uuid.uuid4().hex
    lease_expires = (datetime.now(timezone.utc) + timedelta(hours=24)).isoformat()
    scoped = bool(str(path_prefix or "").strip()) or max_files is not None
    inventory_revision, full_counts, scope_counts = read_retry(lambda conn: (
        int(conn.execute(
            "SELECT inventory_revision FROM verification_code_inventory_state WHERE state_id=1"
        ).fetchone()[0]),
        eligible_counts(conn, workspace),
        eligible_counts(conn, workspace, path_prefix=path_prefix,
                        max_files=max_files) if scoped else None,
    ))
    audited, eligible_files, eligible_chunks = scope_counts or full_counts

    # Read, decide, then commit the decision and everything that follows from it in ONE transaction.
    # Every shard read below, including the profile plans and the projection's page accounting,
    # happens here rather than inside the batch: a batch holds the funnel's dispatch lock for its
    # whole transaction, and the assertions leading the batch are what make a stale read safe.
    #
    # One typed ``vector/build-state`` carries the build-control singleton and the storage
    # calibration row together: the decision below turns on both, and reading them
    # in two requests gave the state between them a window to move.
    shard_state = vector_store.build_state("code-vectors", storage_layout_id=DEFAULT_LAYOUT)
    current = shard_state["control"]
    file_key, file_spec, file_plan, file_committed = _profile_plan("file", revision)
    chunk_key, chunk_spec, chunk_plan, chunk_committed = _profile_plan("chunk", revision)
    lease_token = new_lease_token
    if current and current["state"] not in {"idle", "interrupted", "failed"}:
        same_build = (int(current["file_profile_key"] or 0) == file_key
                      and int(current["chunk_profile_key"] or 0) == chunk_key)
        try:
            lease_live = (datetime.fromisoformat(str(current["lease_expires_at"]))
                          > datetime.now(timezone.utc))
        except (TypeError, ValueError):
            lease_live = True
        if not same_build or (
            lease_live and (not existing_lease_token or existing_lease_token != current["lease_token"])
        ):
            raise _build_denial(
                "DENIED_CODE_VECTOR_BUILD_LEASE_ACTIVE",
                {
                    "state": current["state"],
                    "lease_expires_at": current["lease_expires_at"],
                    "required_action": display.text('core.manage.vector_build.profile.lease',
                                           lease_token=display.capture(display.text('field.lease_token'))),
                },
                exit_code=2,
            )
        if lease_live:
            lease_token = str(current["lease_token"])
    active = len(vector_store.profile_read(
        "code-vectors", scope="file", state="active")["profiles"])
    approval_kind = None if int(active) and file_spec["state"] == "active" else "profile_upgrade" if int(active) else "initial_bulk"
    # The calibration write below rewrites the shipped baseline constants while the funnel's own
    # COALESCE subqueries preserve exactly the three local samples, so the projection is computed
    # from the row this same transaction is about to leave behind rather than from the one it is
    # replacing.
    calibration_row = shard_state["calibration"]
    local = (
        (int(calibration_row["local_sample_vector_count"]),
         int(calibration_row["local_allocated_page_bytes"]),
         int(calibration_row["local_peak_transient_bytes"]))
        if calibration_row else (0, 0, 0)
    )
    projection, persist_projection = capacity_projection(
        committed_files=0 if scoped else file_committed,
        committed_chunks=0 if scoped else chunk_committed,
        calibration=(RAW_BYTES_PER_VECTOR, BASELINE_SAMPLE_VECTORS, BASELINE_ALLOCATED_PAGE_BYTES,
                     BASELINE_PEAK_TRANSIENT_BYTES, *local),
        file_key=file_key,
        chunk_key=chunk_key,
        file_spec=file_spec,
        chunk_spec=chunk_spec,
        checked_at=checked_at,
        available=available,
        approval_kind=approval_kind,
        confirmed_hash=confirmed_projection,
        revision=inventory_revision,
        audited=audited,
        eligible_files=eligible_files,
        eligible_chunks=eligible_chunks,
    )
    projection["conservative"] = scoped
    projection["reuse_credit"] = "excluded-for-selected-scope" if scoped else "current-profile-counts"
    _guarded(
        lambda: vector_store.build_prepare(
            "code-vectors",
            checked_at=checked_at,
            inventory_revision=inventory_revision,
            lease_token=lease_token,
            lease_expires_at=lease_expires,
            expect_control_state=str(current["state"]) if current else None,
            profiles=[
                {**file_plan, "expected_vector_count": full_counts[1]},
                {**chunk_plan, "expected_vector_count": full_counts[2]},
            ],
            calibration={
                "storage_layout_id": DEFAULT_LAYOUT,
                "storage_type": "float32",
                "dimensions": embedding_dimensions(),
                "raw_bytes_per_vector": RAW_BYTES_PER_VECTOR,
                "baseline_sample_vector_count": BASELINE_SAMPLE_VECTORS,
                "baseline_allocated_page_bytes": BASELINE_ALLOCATED_PAGE_BYTES,
                "baseline_peak_transient_bytes": BASELINE_PEAK_TRANSIENT_BYTES,
                "calibration_version": CALIBRATION_VERSION,
                "last_checked": checked_at,
            },
            projection=persist_projection,
        ),
        code="DENIED_CODE_VECTOR_STATE_CHANGED",
        details={"required_action": _original_action(display.text('core.manage.vector_build.profile.changed',
                                        rebuild=display.capture(_rebuild_command())), 'another vector operation changed the build state; rerun vector-update')},
    )
    # AFTER the shard transaction returns, never before. This is the transition that
    # takes the lease, and ``vector_update`` does not project until generation has finished
    # (``generation.py:600``), ``DENIED_CODE_VECTOR_SCOPE_EMPTY`` and
    # ``DENIED_CODE_VECTOR_CAPACITY_APPROVAL_REQUIRED`` both raise in between. A build holding a lease is
    # exactly the state the projection was built for, so it records its own.
    status_projection.project(source="build", observed_at=checked_at)
    return {
        "status": "OK",
        "file_profile": {"profile_key": file_key, **file_spec},
        "chunk_profile": {"profile_key": chunk_key, **chunk_spec},
        "lease_token": lease_token,
        "fenced_inventory_revision": inventory_revision,
        "capacity": projection,
    }


def profile_inspect() -> dict[str, object]:
    """Read every code-vector model profile without loading a model."""

    # The reported columns, in the order the payload renders them. Deliberately a subset of the
    # typed read's row: ``generator_config_json`` and ``profile_sha256`` are identity inputs an
    # inspection payload has no use for, and the payload count is reported as
    # ``committed_vector_count`` (the profile's own claim), because a disagreement between the two
    # is an integrity invariant to report, not a number for this surface to quietly substitute.
    REPORTED = (
        "profile_key", "profile_id", "generator_id", "generator_revision", "dimensions",
        "storage_type", "context_policy", "state", "expected_vector_count",
        "committed_vector_count", "validated_inventory_revision", "failure_code", "created_at",
        "updated_at", "validated_at", "activated_at", "retired_at", "payload_pruned_at",
    )

    def read(conn: Any) -> dict[str, object]:
        profiles: dict[str, list[dict[str, object]]] = {}
        for scope in ("file", "chunk"):
            profiles[scope] = [
                {name: row[name] for name in REPORTED if row.get(name) is not None}
                for row in vector_store.profile_read("code-vectors", scope=scope)["profiles"]
            ]
        reranker_columns = (
            "reranker_profile_key,profile_id,generator_id,generator_revision,context_policy,state,"
            "default_candidate_count,maximum_candidate_count,default_result_count,preceding_line_count,"
            "following_line_count,query_token_limit,pair_token_limit,failure_code,created_at,updated_at,"
            "validated_at,activated_at,retired_at"
        )
        rerankers = conn.execute(
            f"SELECT {reranker_columns} FROM code_vector_reranker_profiles ORDER BY reranker_profile_key"
        ).fetchall()
        return {
            "status": "OK",
            "profiles": profiles,
            "rerankers": [
                {name: value for name, value in zip(reranker_columns.split(","), row) if value is not None}
                for row in rerankers
            ],
        }

    return read_retry(read)


def release_build() -> None:
    """Release an explicitly finished isolated test operation without validating production coverage."""

    checked_at = _now()
    vector_store.build_transition("code-vectors", to="idle", checked_at=checked_at)
    status_projection.project(source="build", observed_at=checked_at)


def mark_build_interrupted(code: str = "BUILD_INTERRUPTED") -> None:
    """Release the live lease while preserving committed candidate batches for resume."""

    checked_at = _now()
    vector_store.build_transition(
        "code-vectors", to="interrupted", checked_at=checked_at, error_code=code[:128])
    # AFTER the shard transaction returns, never before. An interrupt is exactly the
    # state a no-start status read most needs to see, and it is reached by a raise: projecting from
    # the caller's success path would leave this one unprojected.
    status_projection.project(source="build", observed_at=checked_at)


def mark_build_failed(code: str) -> None:
    """Release a failed build lease and surface both candidate profiles through the Bell view.

    Each profile is selected by the correlated subquery rather than by a key read beforehand, so
    the whole failure lands as one transaction with nothing to re-assert: an already-active profile
    is excluded by the same statement that would have updated it."""

    checked_at = _now()
    vector_store.build_transition(
        "code-vectors", to="failed", checked_at=checked_at, error_code=code[:128],
        fail_candidate_profiles=True)
    # A failed build leaves both candidate profiles failed, so a rebuild IS outstanding, this lane
    # is one of exactly two places that knows that as a fact rather than a guess.
    status_projection.project(source="build", observed_at=checked_at, rebuild_required=True)


def complete_active_update(file_key: int, chunk_key: int, revision: int) -> dict[str, object]:
    """Validate routine active-profile coverage and return the build control to idle."""

    checked_at = _now()
    current_revision = int(read_retry(lambda conn: conn.execute(
        "SELECT inventory_revision FROM verification_code_inventory_state WHERE state_id=1"
    ).fetchone()[0]))
    if current_revision != revision:
        raise _build_denial(
            "DENIED_CODE_VECTOR_INVENTORY_FENCE_CHANGED",
            {"expected_revision": revision, "current_revision": current_revision, "required_action": _original_action(display.text('core.manage.vector_build.profile.resume',
                                                                                                         rebuild=display.capture(_rebuild_command())), 'resume vector-update')},
            exit_code=2,
        )

    # Prove every scope before writing any, and prove it again inside the transaction that writes:
    # the read below produces the operator-facing denial, and ``vector/profile-validate`` makes the
    # same coverage fact a precondition of the commit itself.
    scopes: list[dict[str, Any]] = []
    for scope, key in (("file", file_key), ("chunk", chunk_key)):
        rows = vector_store.profile_read("code-vectors", scope=scope, profile_key=key)["profiles"]
        profile = rows[0] if rows else None
        # The state, the expectation, and the payload count come off ONE typed read, so the denial
        # below can never be built from a profile row and a count that describe different moments.
        actual = int(profile["payload_rows"]) if profile else 0
        if not profile or profile["state"] != "active" or actual != int(profile["expected_vector_count"]):
            raise _build_denial(
                "DENIED_CODE_VECTOR_COVERAGE_INCOMPLETE",
                {"scope": scope,
                 "expected": int(profile["expected_vector_count"]) if profile else None,
                 "committed": actual, "required_action": _original_action(display.text('core.manage.vector_build.profile.resume',
                                                             rebuild=display.capture(_rebuild_command())), 'resume vector-update')},
                exit_code=2,
            )
        scopes.append({"scope": scope, "profile_key": key})
    _guarded(
        lambda: vector_store_maintenance.profile_validate(
            "code-vectors", mode="active", revision=revision, checked_at=checked_at,
            scopes=scopes),
        code="DENIED_CODE_VECTOR_COVERAGE_INCOMPLETE",
        details={"required_action": _original_action(display.text('core.manage.vector_build.profile.resume',
                                        rebuild=display.capture(_rebuild_command())), 'resume vector-update')},
    )
    return {"status": "OK", "state": "active", "inventory_revision": revision}


def validate_built_profiles(file_key: int, chunk_key: int, revision: int) -> dict[str, object]:
    """Fence complete payload coverage and move a candidate to owner-gated readiness."""

    checked_at = _now()
    current_revision = int(read_retry(lambda conn: conn.execute(
        "SELECT inventory_revision FROM verification_code_inventory_state WHERE state_id=1"
    ).fetchone()[0]))
    if current_revision != revision:
        raise _build_denial(
            "DENIED_CODE_VECTOR_INVENTORY_FENCE_CHANGED",
            {"expected_revision": revision, "current_revision": current_revision, "required_action": _original_action(display.text('core.manage.vector_build.profile.inventory',
                                                                                                         rebuild=display.capture(_rebuild_command())), 'resume vector-update against the current inventory')},
            exit_code=2,
        )

    # EVERY scope is proven before ANY scope is written, and the proof rides inside the transaction
    # that writes. Validating and writing per scope in one pass left a file profile marked ready
    # while the chunk scope failed, and that half-validated profile fails the whole-database
    # integrity scan; the preconditions also pin the exact profile hashes the returned confirmation
    # is built from, so a hash the caller is handed can only describe what was committed.
    scopes: list[dict[str, Any]] = []
    specs: list[str] = []
    for scope, key in (("file", file_key), ("chunk", chunk_key)):
        rows = vector_store.profile_read("code-vectors", scope=scope, profile_key=key)["profiles"]
        row = rows[0] if rows else None
        actual = int(row["payload_rows"]) if row else 0
        if not row or actual != int(row["expected_vector_count"]):
            raise _build_denial(
                "DENIED_CODE_VECTOR_COVERAGE_INCOMPLETE",
                {"scope": scope,
                 "expected": int(row["expected_vector_count"]) if row else None,
                 "committed": actual, "required_action": _original_action(display.text('core.manage.vector_build.profile.resume',
                                                             rebuild=display.capture(_rebuild_command())), 'resume vector-update')},
                exit_code=2,
            )
        scopes.append({"scope": scope, "profile_key": key,
                       "profile_sha256": str(row["profile_sha256"])})
        specs.append(str(row["profile_sha256"]))
    _guarded(
        lambda: vector_store_maintenance.profile_validate(
            "code-vectors", mode="candidate", revision=revision, checked_at=checked_at,
            scopes=scopes,
            lease_expires_at=(datetime.now(timezone.utc) + timedelta(hours=24)).isoformat()),
        code="DENIED_CODE_VECTOR_COVERAGE_INCOMPLETE",
        details={"required_action": _original_action(display.text('core.manage.vector_build.profile.resume',
                                        rebuild=display.capture(_rebuild_command())), 'resume vector-update')},
    )
    return {
        "status": "OK",
        "state": "awaiting_promotion",
        "promotion_confirmation_sha256": _sha({
            "file_profile_sha256": specs[0],
            "chunk_profile_sha256": specs[1],
            "inventory_revision": revision,
        }),
        "required_action": word('runtime.code_vectors.required_action.review_validation_promote_profile'),
    }


def finish_vector_build(
    file_key: int, chunk_key: int, revision: int, *, allow_partial: bool,
    verify_sources: Callable[[], None],
) -> dict[str, object]:
    """Complete verified corpus coverage, or retain a selected partial pass for an explicit resume."""

    coverage: dict[str, dict[str, int]] = {}
    states: list[str] = []
    for scope, key in (("file", file_key), ("chunk", chunk_key)):
        rows = vector_store.profile_read("code-vectors", scope=scope, profile_key=key)["profiles"]
        if not rows:
            raise _build_denial(
                "DENIED_CODE_VECTOR_COVERAGE_INCOMPLETE",
                {"scope": scope, "required_action": display.text('core.manage.vector_build.profile.missing',
                                                        rebuild=display.capture(_rebuild_command()))},
                exit_code=2,
            )
        row = rows[0]
        expected, committed = int(row["expected_vector_count"]), int(row["payload_rows"])
        coverage[scope] = {"expected": expected, "committed": committed,
                           "remaining": expected - committed}
        states.append(str(row["state"]))
    if states.count("active") == 1:
        raise _build_denial(
            "DENIED_CODE_VECTOR_PROFILE_PAIR",
            {"states": states,
             "required_action": display.text('core.manage.vector_build.profile.pair')},
            exit_code=2,
        )
    if any(row["remaining"] != 0 for row in coverage.values()):
        if allow_partial and all(row["remaining"] >= 0 for row in coverage.values()):
            mark_build_interrupted("VECTOR_SCOPE_INCOMPLETE")
            return {
                "state": "incomplete", "coverage": coverage,
                "required_action": word('runtime.code_vectors.required_action.resume_manage_vector_rebuild'),
            }
        raise _build_denial(
            "DENIED_CODE_VECTOR_COVERAGE_INCOMPLETE",
            {"coverage": coverage,
             "required_action": display.text('core.manage.vector_build.profile.coverage',
                                    audit=display.capture(_audit_command()),
                                    rebuild=display.capture(_rebuild_command()))},
            exit_code=2,
        )
    verify_sources()
    completion = (complete_active_update(file_key, chunk_key, revision)
                  if states == ["active", "active"]
                  else validate_built_profiles(file_key, chunk_key, revision))
    status_projection.project(source="build", observed_at=_now(),
                              rebuild_required=completion["state"] != "active")
    return {**completion, "coverage": coverage}
