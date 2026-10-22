"""Code-vector Float32 storage calibration and exact current-inventory capacity projection."""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Any

from kaizen_components.language_text import word
from ..denials import KaizenDenied
from .chunking import chunk_source


DEFAULT_LAYOUT = "qwen-f32-4096-v1"
RAW_BYTES_PER_VECTOR = 16_384
BASELINE_SAMPLE_VECTORS = 10_000
# Approved local 10,000-vector Turso fixture; the code-vector lane never regenerates it automatically.
BASELINE_ALLOCATED_PAGE_BYTES = 168_988_672
BASELINE_PEAK_TRANSIENT_BYTES = 3_944_983
CALIBRATION_VERSION = 1


def scope_clause(path_prefix: str | None) -> tuple[str, tuple[object, ...]]:
    """Match one workspace-relative directory subtree or one exact file; empty selects the whole corpus."""

    prefix = str(path_prefix or "").strip().replace("\\", "/").strip("/")
    if not prefix:
        return "", ()
    pattern = prefix.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    # A file at the workspace root sits in the root directory, whose path is empty.
    return (
        " AND (d.path=? OR d.path LIKE ? ESCAPE '\\' "
        "OR (CASE WHEN d.path='' THEN f.filename ELSE d.path||'/'||f.filename END)=?)",
        (prefix, f"{pattern}/%", prefix),
    )


SCOPED_ORDER = "ORDER BY d.path COLLATE BINARY,f.filename COLLATE BINARY,f.file_id"


def eligible_counts(
    conn: Any, workspace: Path, *, path_prefix: str | None = None, max_files: int | None = None
) -> tuple[int, int, int]:
    """Count audited files and eligible file/chunk vectors within the selected scope.

    ``max_files`` truncates the same deterministic ordering the build walks, so the projection
    a user approves covers exactly the work the run will perform.

    The chunk count is measured by parsing each eligible file, because a block is a fact about
    syntax and the inventory records files. That is the same read the build itself performs, paid
    once more so the number a user approves is the number of vectors the run will write rather than
    an average applied to a file count.
    """

    clause, params = scope_clause(path_prefix)
    rows = conn.execute(
        "SELECT f.total_line_count-f.blank_line_count,d.path,f.filename FROM verification_code_files f "
        "JOIN verification_code_directories d ON d.directory_id=f.directory_id "
        f"WHERE 1=1{clause} {SCOPED_ORDER}",
        params,
    ).fetchall()
    eligible = [
        (f"{row[1]}/{row[2]}" if row[1] else str(row[2])) for row in rows if int(row[0]) > 0
    ]
    if max_files is not None:
        eligible = eligible[:max_files]
    return len(rows), len(eligible), sum(_chunk_count(workspace / relative) for relative in eligible)


def _chunk_count(path: Path) -> int:
    """How many blocks one file yields, or none when it cannot be read as text.

    An unreadable file is counted as zero rather than refused here: the projection sizes work, and
    the build is the pass that decides what an undecodable file means.
    """

    try:
        text = path.read_bytes().decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
    except (OSError, UnicodeDecodeError):
        return 0
    return len(chunk_source(text, path.suffix))


def _effective_bytes(row: tuple[Any, ...]) -> tuple[int, int, str]:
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
    chunk_hash: str,
    revision: int,
    eligible: int,
    committed: int,
    effective: int,
    required: int,
) -> str:
    value = {
        "storage_layout_id": layout,
        "file_profile_sha256": file_hash,
        "chunk_profile_sha256": chunk_hash,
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
    committed_chunks: int,
    calibration: tuple[object, ...] | None,
    file_key: int,
    chunk_key: int,
    file_spec: dict[str, object],
    chunk_spec: dict[str, object],
    checked_at: str,
    available: int,
    approval_kind: str | None,
    confirmed_hash: str | None,
    revision: int,
    audited: int,
    eligible_files: int,
    eligible_chunks: int,
) -> tuple[dict[str, object], dict[str, object]]:
    """Compute the exact current-build projection, and the typed row the caller persists with it.

    Every shard fact this needs is INJECTED. The control-plane inventory facts (revision + eligible
    counts) are read by the caller against the control database because a single statement cannot
    join across the store boundary; ``calibration`` is the seven-value storage row
    in ``_effective_bytes`` order, injected because the caller's transaction rewrites that row and
    the projection has to be computed from the values it is about to leave behind rather than the
    ones it is replacing; and the two committed payload counts arrive the same
    way, off the caller's typed ``vector/profile-read``, which already carries a payload count per
    profile. So this function holds no shard connection and performs no shard read
    but the two bounded ``shard_pragma`` round trips.

    Those two still happen BEFORE the caller's ``vector/build-prepare`` request, never inside it: a
    typed mutation holds the funnel's dispatch lock for its whole transaction
    (``vector_funnel.FunnelService.handle``), so a nested funnel request issued from within one would
    deadlock against its own holder. The row is RETURNED rather than written so it commits with the
    rest of the caller's transaction."""

    if not calibration:
        raise KaizenDenied(
            "DENIED_CODE_VECTOR_STORAGE_BASELINE_UNAVAILABLE",
            {"required_action": word('runtime.code_vectors.required_action.restore_shipped_qwen_f32')},
            exit_code=2,
        )
    effective, peak, source = _effective_bytes(calibration)
    eligible = eligible_files + eligible_chunks
    committed = min(eligible, int(committed_files) + int(committed_chunks))
    remaining = eligible - committed
    from .. import vector_store_maintenance

    page_size = int(vector_store_maintenance.shard_pragma("code-vectors", "page_size"))
    reusable = page_size * int(vector_store_maintenance.shard_pragma("code-vectors", "freelist_count"))
    persistent = eligible * effective
    remaining_payload = remaining * effective
    growth = max(0, remaining_payload - reusable)
    required = growth + peak
    projected_remaining = available - required
    projection_hash = _projection_hash(
        layout=DEFAULT_LAYOUT,
        file_hash=str(file_spec["profile_sha256"]),
        chunk_hash=str(chunk_spec["profile_sha256"]),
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
    # facts and the funnel decides how they are stored.
    persist = {
        "storage_layout_id": DEFAULT_LAYOUT,
        "file_profile_key": file_key,
        "chunk_profile_key": chunk_key,
        "inventory_revision": revision,
        "projection_sha256": projection_hash,
        "audited_file_count": audited,
        "eligible_file_vector_count": eligible_files,
        "eligible_chunk_vector_count": eligible_chunks,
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
        "eligible_chunk_vector_count": eligible_chunks,
        "eligible_vector_count": eligible,
        "committed_target_vector_count": committed,
        "remaining_vector_count": remaining,
        "average_eligible_chunks_per_file": eligible_chunks / audited if audited else 0.0,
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
