"""Q12 Float32 storage calibration and exact current-inventory capacity projection."""

from __future__ import annotations

import hashlib
import json
import math
from typing import Any

from ..denials import KaizenDenied


DEFAULT_LAYOUT = "qwen-f32-4096-v1"
RAW_BYTES_PER_VECTOR = 16_384
BASELINE_SAMPLE_VECTORS = 10_000
# Approved local 10,000-vector Turso fixture; Q12 never regenerates it automatically.
BASELINE_ALLOCATED_PAGE_BYTES = 168_988_672
BASELINE_PEAK_TRANSIENT_BYTES = 3_944_983
CALIBRATION_VERSION = 1


def scope_clause(path_prefix: str | None) -> tuple[str, tuple[object, ...]]:
    """Match one DEVROOT-relative directory subtree or one exact file; empty selects the whole corpus."""

    prefix = str(path_prefix or "").strip().replace("\\", "/").strip("/")
    if not prefix:
        return "", ()
    pattern = prefix.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return (
        " AND (d.path=? OR d.path LIKE ? ESCAPE '\\' OR d.path||'/'||f.filename=?)",
        (prefix, f"{pattern}/%", prefix),
    )


SCOPED_ORDER = "ORDER BY d.path COLLATE BINARY,f.filename COLLATE BINARY,f.file_id"


def eligible_counts(
    conn: Any, *, path_prefix: str | None = None, max_files: int | None = None
) -> tuple[int, int, int]:
    """Count audited files and eligible file/line vectors within the selected scope.

    ``max_files`` truncates the same deterministic ordering the build walks, so the projection
    a user approves covers exactly the work the run will perform (ARC-048)."""

    clause, params = scope_clause(path_prefix)
    if not clause and max_files is None:
        files = int(conn.execute(
            "SELECT COUNT(*) FROM verification_code_files f WHERE EXISTS "
            "(SELECT 1 FROM verification_code_lines l WHERE l.file_id=f.file_id AND l.is_blank=0)"
        ).fetchone()[0])
        lines = int(conn.execute(
            "SELECT COUNT(*) FROM verification_code_lines WHERE is_blank=0"
        ).fetchone()[0])
        audited = int(conn.execute("SELECT COUNT(*) FROM verification_code_files").fetchone()[0])
        return audited, files, lines
    rows = conn.execute(
        "SELECT (SELECT COUNT(*) FROM verification_code_lines l "
        "WHERE l.file_id=f.file_id AND l.is_blank=0) FROM verification_code_files f "
        "JOIN verification_code_directories d ON d.directory_id=f.directory_id "
        f"WHERE 1=1{clause} {SCOPED_ORDER}",
        params,
    ).fetchall()
    counts = [int(row[0]) for row in rows if int(row[0])]
    if max_files is not None:
        counts = counts[:max_files]
    return len(rows), len(counts), sum(counts)


def _effective_bytes(row: tuple[object, ...]) -> tuple[int, int, str]:
    raw, baseline_count, baseline_bytes, baseline_peak, local_count, local_bytes, local_peak = map(int, row)
    candidates = [raw]
    if baseline_count:
        candidates.append(math.ceil(baseline_bytes / baseline_count))
    if local_count:
        candidates.append(math.ceil(local_bytes / local_count))
    return (
        max(candidates),
        max(baseline_peak, local_peak),
        "shipped_and_local" if local_count else "shipped_baseline",
    )


def _projection_hash(
    *,
    layout: str,
    file_hash: str,
    line_hash: str,
    revision: int,
    eligible: int,
    committed: int,
    effective: int,
    required: int,
) -> str:
    value = {
        "storage_layout_id": layout,
        "file_profile_sha256": file_hash,
        "line_profile_sha256": line_hash,
        "inventory_revision": revision,
        "eligible_vector_count": eligible,
        "committed_target_vector_count": committed,
        "effective_bytes_per_vector": effective,
        "required_free_bytes": required,
    }
    canonical = json.dumps(value, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def capacity_projection(
    *,
    committed_files: int,
    committed_lines: int,
    calibration: tuple[object, ...] | None,
    file_key: int,
    line_key: int,
    file_spec: dict[str, object],
    line_spec: dict[str, object],
    checked_at: str,
    available: int,
    approval_kind: str | None,
    confirmed_hash: str | None,
    revision: int,
    audited: int,
    eligible_files: int,
    eligible_lines: int,
) -> tuple[dict[str, object], dict[str, object]]:
    """Compute the exact current-build projection, and the typed row the caller persists with it.

    Every shard fact this needs is INJECTED. The control-plane inventory facts (revision + eligible
    counts) are read by the caller against the control database because a single statement can no
    longer join across the store boundary (ARC-053); ``calibration`` is the seven-value storage row
    in ``_effective_bytes`` order, injected because the caller's transaction rewrites that row and
    the projection has to be computed from the values it is about to leave behind rather than the
    ones it is replacing; and since plan task 6.1 the two committed payload counts arrive the same
    way, off the caller's typed ``vector/profile-read``, which already carries a payload count per
    profile. That removes this function's shard connection entirely — it now performs no shard read
    but the two bounded ``shard_pragma`` round trips.

    Those two still happen BEFORE the caller's ``vector/build-prepare`` request, never inside it: a
    typed mutation holds the funnel's dispatch lock for its whole transaction
    (``vector_funnel.FunnelService.handle``), so a nested funnel request issued from within one would
    deadlock against its own holder. The row is RETURNED rather than written so it commits with the
    rest of the caller's transaction."""

    if not calibration:
        raise KaizenDenied(
            "DENIED_Q12_STORAGE_BASELINE_UNAVAILABLE",
            {"required_action": "restore the shipped qwen-f32-4096-v1 storage calibration row"},
            exit_code=2,
        )
    effective, peak, source = _effective_bytes(calibration)
    eligible = eligible_files + eligible_lines
    committed = min(eligible, int(committed_files) + int(committed_lines))
    remaining = eligible - committed
    from .. import vector_store

    page_size = int(vector_store.shard_pragma("code-vectors", "page_size"))
    reusable = page_size * int(vector_store.shard_pragma("code-vectors", "freelist_count"))
    persistent = eligible * effective
    remaining_payload = remaining * effective
    growth = max(0, remaining_payload - reusable)
    required = growth + peak
    projected_remaining = available - required
    projection_hash = _projection_hash(
        layout=DEFAULT_LAYOUT,
        file_hash=str(file_spec["profile_sha256"]),
        line_hash=str(line_spec["profile_sha256"]),
        revision=revision,
        eligible=eligible,
        committed=committed,
        effective=effective,
        required=required,
    )
    confirmed = confirmed_hash == projection_hash
    if projected_remaining < 0:
        state = "insufficient_space"
    elif approval_kind and not confirmed:
        state = "approval_required"
    else:
        state = "ready"
    # The projection row as TYPED FIELDS, not as a statement. ``vector_funnel._PROJECTION_FIELDS``
    # declares the same names in the same order and owns the INSERT, so this function names the
    # facts and the funnel decides how they are stored (ARC-064).
    persist = {
        "storage_layout_id": DEFAULT_LAYOUT,
        "file_profile_key": file_key,
        "line_profile_key": line_key,
        "inventory_revision": revision,
        "projection_sha256": projection_hash,
        "audited_file_count": audited,
        "eligible_file_vector_count": eligible_files,
        "eligible_line_vector_count": eligible_lines,
        "eligible_vector_count": eligible,
        "committed_target_vector_count": committed,
        "remaining_vector_count": remaining,
        "effective_bytes_per_vector": effective,
        "projected_persistent_bytes": persistent,
        "projected_remaining_payload_bytes": remaining_payload,
        "reusable_page_bytes": reusable,
        "projected_filesystem_growth_bytes": growth,
        "peak_transient_bytes": peak,
        "required_free_bytes": required,
        "available_free_bytes": available,
        "projected_remaining_bytes": projected_remaining,
        "calculation_source": source,
        "state": state,
        "approval_kind": approval_kind if state != "ready" else None,
        "confirmed_projection_sha256": projection_hash if confirmed else None,
        "confirmed_at": checked_at if confirmed else None,
        "last_checked": checked_at,
    }
    return {
        "storage_layout_id": DEFAULT_LAYOUT,
        "projection_sha256": projection_hash,
        "audited_file_count": audited,
        "eligible_file_vector_count": eligible_files,
        "eligible_line_vector_count": eligible_lines,
        "eligible_vector_count": eligible,
        "committed_target_vector_count": committed,
        "remaining_vector_count": remaining,
        "average_eligible_lines_per_file": eligible_lines / audited if audited else 0.0,
        "effective_bytes_per_vector": effective,
        "projected_persistent_bytes": persistent,
        "projected_filesystem_growth_bytes": growth,
        "peak_transient_bytes": peak,
        "required_free_bytes": required,
        "available_free_bytes": available,
        "projected_remaining_bytes": projected_remaining,
        "calculation_source": source,
        "state": state,
        **({"approval_kind": approval_kind} if approval_kind and state != "ready" else {}),
    }, persist
