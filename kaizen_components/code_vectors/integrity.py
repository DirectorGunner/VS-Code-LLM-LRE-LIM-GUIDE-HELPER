"""Application-level integrity invariants for code audit inventory references and the code-vector plane.

Control-plane invariants run on the
caller's control-database connection; vector-plane invariants run through the code-vectors corpus
funnel; the legs that span both planes are app-side id-set diffs.
"""

from __future__ import annotations

import json
from typing import Any

from .model_runtime import ATTENTION_IMPLEMENTATION, MODEL_CONTEXT_LIMIT, model_id


# (storage, payload table) per chunk-scope vector table. The storage selects the table inside the
# typed enumeration op; the table name stays here because it is what the invariant sample reports.
_CHUNK_VECTOR_TABLES = (
    ("float32", "code_vector_chunk_f32"),
    ("float64", "code_vector_chunk_f64"),
)
_ACTIVE_BUILD_STATES = frozenset({
    "building", "validating", "awaiting_promotion", "promoting",
    "smoke_testing", "cleaning", "rolling_back",
})


def _invariant(name: str, rows: list[dict[str, object]]) -> dict[str, object]:
    return {"invariant": name, "violations": len(rows), "sample": rows[:6]}


class _Violations:
    """A running violation count with a bounded sample, for the legs that are paged.

    A paged leg cannot hold its rows: at corpus scale a fully violating table returns more rows than
    memory or a loopback frame should carry, which is the whole reason the enumeration is paged. The
    count is therefore folded page by page and only the first six rows are kept: the same six
    ``_invariant`` would have reported, and the same count it would have reported had it been able
    to hold them all.
    """

    def __init__(self) -> None:
        self.count = 0
        self.sample: list[dict[str, object]] = []

    def add(self, row: dict[str, object]) -> None:
        self.count += 1
        if len(self.sample) < 6:
            self.sample.append(row)

    def as_invariant(self, name: str) -> dict[str, object]:
        """Named ``as_invariant`` so the domain-map AST sweep still discovers the name it emits.

        ``tests/integrity_cases/domain_map.py:32`` finds every invariant name a scanner can emit by
        matching a call whose function name ends in ``_invariant``. A method called plainly
        ``invariant`` is invisible to it, and an invariant with no declared domain would then land
        silently in whichever bucket happened to be the default, the exact drift that sweep exists
        to catch.
        """
        return {"invariant": name, "violations": self.count, "sample": list(self.sample)}


def scan_code_line_audit_invariants(conn: Any) -> list[dict[str, object]]:
    """Control-plane invariants (inventory + reranker config) on the control-DB connection."""

    results: list[dict[str, object]] = []
    singleton = []
    state_rows = conn.execute(
        "SELECT state_id,inventory_revision FROM verification_code_inventory_state"
    ).fetchall()
    if len(state_rows) > 1 or (state_rows and int(state_rows[0][0]) != 1):
        singleton.append({"table": "verification_code_inventory_state", "rows": len(state_rows)})
    root = conn.execute(
        "SELECT directory_id,parent_directory_id,path,name FROM verification_code_directories WHERE directory_id=1"
    ).fetchone()
    if root and tuple(root) != (1, None, "", ""):
        singleton.append({"table": "verification_code_directories", "row": list(root)})
    results.append(_invariant("verification_code_singletons", singleton))

    directory_rows = conn.execute(
        "SELECT directory_id,parent_directory_id,path,path_casefold,name,name_casefold "
        "FROM verification_code_directories"
    ).fetchall()
    by_id = {int(row[0]): row for row in directory_rows}
    directory_errors: list[dict[str, object]] = []
    for row in directory_rows:
        directory_id, parent_id, path, folded, name, name_folded = row
        if str(path).casefold() != folded or str(name).casefold() != name_folded:
            directory_errors.append({"directory_id": directory_id, "error": "casefold"})
        if int(directory_id) == 1:
            continue
        parent = by_id.get(int(parent_id)) if parent_id is not None else None
        expected = f"{parent[2]}/{name}".strip("/") if parent else None
        if expected != path:
            directory_errors.append({"directory_id": directory_id, "error": "path_derivation"})
        seen = {int(directory_id)}
        cursor = parent_id
        while cursor is not None and int(cursor) != 1:
            if int(cursor) in seen or int(cursor) not in by_id:
                directory_errors.append({"directory_id": directory_id, "error": "cycle"})
                break
            seen.add(int(cursor))
            cursor = by_id[int(cursor)][1]
    results.append(_invariant("verification_code_directory_graph", directory_errors))

    metric_errors = [
        {"file_id": row[0], "metrics": list(row[1:])}
        for row in conn.execute(
            "SELECT file_id,total_line_count,comment_docstring_line_count,code_line_count,"
            "blank_line_count FROM verification_code_files"
        ).fetchall()
        if int(row[2]) + int(row[3]) + int(row[4]) > int(row[1])
    ]
    results.append(_invariant("verification_code_file_metrics", metric_errors))

    reranker_errors: list[dict[str, object]] = []
    for row in conn.execute(
        "SELECT profile_id,generator_id,generator_config_json,query_token_limit,pair_token_limit,"
        "state,validated_at,activated_at,retired_at "
        "FROM code_vector_reranker_profiles"
    ).fetchall():
        (
            profile_id, generator_id, config_json, query_limit, pair_limit,
            state, validated_at, activated_at, retired_at,
        ) = row
        if state in {"ready", "active"} and not validated_at:
            reranker_errors.append({"profile_id": profile_id, "error": "reranker_validated_at"})
        if state == "active" and not activated_at:
            reranker_errors.append({"profile_id": profile_id, "error": "reranker_activated_at"})
        if state == "retired" and not retired_at:
            reranker_errors.append({"profile_id": profile_id, "error": "reranker_retired_at"})
        if state == "active":
            try:
                config = json.loads(str(config_json))
            except (TypeError, ValueError):
                config = {}
            expected = {
                "attention_implementation": ATTENTION_IMPLEMENTATION,
                "checkpoint_precision": "native-model-config",
                "context_mode": "full-selected-profile",
                "logits_to_keep": 1,
                "offload": "none",
                "pair_token_limit": MODEL_CONTEXT_LIMIT,
                "quantization": "none",
                "query_token_limit": MODEL_CONTEXT_LIMIT,
                "score_precision": "float32",
                "use_cache": False,
            }
            if (
                generator_id != model_id("reranker")
                or int(query_limit) != MODEL_CONTEXT_LIMIT
                or int(pair_limit) != MODEL_CONTEXT_LIMIT
                or any(config.get(key) != value for key, value in expected.items())
            ):
                reranker_errors.append({"profile_id": profile_id, "error": "reranker_runtime_contract"})
    results.append(_invariant("code_vector_reranker_profiles", reranker_errors))
    return results


def scan_code_vector_shard_invariants() -> list[dict[str, object]]:
    """Vector-plane invariants through the code-vectors funnel, with control facts fetched app-side.

    Skips cleanly (single note, zero violations) when the shard has never been created: a fresh
    workspace with no vector build has nothing to scan and must not spawn a funnel just for an integrity scan.
    """
    from .. import vector_store
    from ..db import read_retry
    from ..vector_registry import corpus_row, shard_file

    results: list[dict[str, object]] = []
    try:
        row = corpus_row("code-vectors")
    except Exception:
        return [_invariant("code_vector_shard", [])]
    if not shard_file(row).exists():
        return [_invariant("code_vector_shard", [])]

    def control_reader(conn):
        # A shard file can exist while the control inventory state was never seeded;
        # scan that as "no fenced revision" instead of failing the whole integrity read.
        revision_row = conn.execute(
            "SELECT inventory_revision FROM verification_code_inventory_state WHERE state_id=1"
        ).fetchone()
        return {
            "file_ids": {int(r[0]) for r in conn.execute(
                "SELECT file_id FROM verification_code_files").fetchall()},
            "file_sha": {int(r[0]): str(r[1]) for r in conn.execute(
                "SELECT file_id,content_sha256 FROM verification_code_files").fetchall()},
            "revision": None if revision_row is None else int(revision_row[0]),
        }

    control_facts = read_retry(control_reader)

    # Every chunk belongs to a file the codebase still holds, and every chunk payload belongs to a
    # registered chunk. Paged, and folded to a count per page: a covered corpus holds more chunk ids
    # than one loopback frame can carry, so the single unbounded SELECT this replaced was refused
    # with PAYLOAD_TOO_LARGE rather than truncated, and accumulating the pages back into one id set
    # would have kept exactly the memory cost the paging exists to remove. Only the shard side is
    # bounded: ``file_ids`` above comes off the local control connection and crosses no frame.
    control_file_ids = control_facts["file_ids"]
    registered: set[int] = set()
    unowned_chunks = _Violations()
    for page in vector_store.iter_chunk_pages("code-vectors"):
        for chunk in page:
            registered.add(int(chunk["chunk_id"]))
            if int(chunk["file_id"]) not in control_file_ids:
                unowned_chunks.add({"chunk_id": int(chunk["chunk_id"]),
                                    "file_id": int(chunk["file_id"])})
    results.append(unowned_chunks.as_invariant("code_vector_chunk_ownership"))

    unregistered = []
    for storage, table in _CHUNK_VECTOR_TABLES:
        count = sum(
            len([owner_id for owner_id in page if owner_id not in registered])
            for page in vector_store.iter_shard_id_pages(
                "code-vectors", scope="chunk", storage=storage)
        )
        if count:
            unregistered.append({"table": table, "rows": count})
    results.append(_invariant("code_vector_chunk_payload_registered", unregistered))

    # Every leg below is a PAGED typed fact folded to a count and a six-row sample. The statements
    # they replace returned every violating row in one response, which the transport refuses rather
    # than truncates once a build covers the repository, the same bound the chunk legs above carry.
    # The count is now the true total: the shape this replaced sampled six rows per scope/storage
    # combination and then reported the SAMPLE's length as the violation count, so a table with a
    # thousand mistyped vectors reported six.
    typed_payload = _Violations()
    for scope, owner in (("file", "file_id"), ("chunk", "chunk_id")):
        for storage in ("float32", "float64"):
            payload = f"code_vector_{scope}_{{}}".format(
                {"float32": "f32", "float64": "f64"}[storage])
            for page in vector_store.iter_integrity_facts(
                "code-vectors", fact="typed_payload_shape", scope=scope, storage=storage
            ):
                for fact in page:
                    typed_payload.add({"table": payload, "profile_key": fact["profile_key"],
                                       owner: fact["owner_id"], "profile_id": fact["profile_id"]})
    results.append(typed_payload.as_invariant("code_vector_native_shape"))

    # File-vector status: the profile/payload legs stay one shard JOIN inside the typed fact; the
    # owner/source legs diff the paged status rows against the control-plane file map app-side.
    status = _Violations()
    for page in vector_store.iter_integrity_facts("code-vectors", fact="file_status_shape"):
        for fact in page:
            if fact["error"] is not None:
                status.add({"profile_key": fact["profile_key"], "file_id": fact["file_id"],
                            "state": fact["state"], "error": fact["error"]})
    for page in vector_store.iter_file_status_pages("code-vectors"):
        for status_row in page:
            file_id = int(status_row["file_id"])
            control_sha = control_facts["file_sha"].get(file_id)
            if control_sha is None:
                status.add({"profile_key": status_row["profile_key"], "file_id": file_id,
                            "error": "owner"})
            elif str(status_row["source_sha256"]) != control_sha:
                status.add({"profile_key": status_row["profile_key"], "file_id": file_id,
                            "error": "source"})
    for storage in ("float32", "float64"):
        for page in vector_store.iter_integrity_facts(
            "code-vectors", fact="payload_without_status", storage=storage
        ):
            for fact in page:
                status.add({"profile_key": fact["profile_key"], "file_id": fact["file_id"],
                            "error": "payload_without_status"})
    results.append(status.as_invariant("code_vector_file_status"))

    # Profiles are bounded by the number of builds ever started, so this leg holds its rows rather
    # than folding them: the count it reports is the true count either way.
    profile_errors: list[dict[str, object]] = []
    for scope in ("file", "chunk"):
        # One typed read per scope. Every profile row carries its own payload count and its
        # chronology, so this loop makes no per-profile round trip.
        rows = vector_store.profile_read("code-vectors", scope=scope)["profiles"]
        for row in rows:
            profile_id, generator_id = row["profile_id"], row["generator_id"]
            config_json, dimensions = row["generator_config_json"], row["dimensions"]
            storage, state = row["storage_type"], row["state"]
            expected, committed = row["expected_vector_count"], row["committed_vector_count"]
            revision = row["validated_inventory_revision"]
            if state in {"ready", "active", "rollback"} and storage not in {"float32", "float64"}:
                profile_errors.append({"profile_id": profile_id, "error": "unimplemented_storage"})
            actual = int(row["payload_rows"])
            if int(committed) != actual:
                profile_errors.append({"profile_id": profile_id, "error": "committed_count", "actual": actual})
            if storage == "float32" and int(dimensions) != 4096 and state in {"ready", "active", "rollback"}:
                profile_errors.append({"profile_id": profile_id, "error": "typed_dimension"})
            if storage == "float32" and state in {"ready", "active", "rollback"}:
                try:
                    config = json.loads(str(config_json))
                except (TypeError, ValueError):
                    config = {}
                expected_config = {
                    "attention_implementation": ATTENTION_IMPLEMENTATION,
                    "checkpoint_precision": "native-model-config",
                    "max_tokens": MODEL_CONTEXT_LIMIT,
                    "normalization_precision": "float32",
                    "offload": "none",
                    "output_precision": "float32",
                    "quantization": "none",
                    "storage_precision": "float32",
                    "use_cache": False,
                }
                if (
                    generator_id != model_id("embedding")
                    or any(config.get(name) != value for name, value in expected_config.items())
                ):
                    profile_errors.append({"profile_id": profile_id, "error": "embedding_runtime_contract"})
            if state in {"ready", "active", "rollback"} and (revision is None or int(committed) != int(expected)):
                profile_errors.append({"profile_id": profile_id, "error": "coverage_or_fence"})
            if state in {"ready", "active", "rollback"} and not row["validated_at"]:
                profile_errors.append({"profile_id": profile_id, "error": "validated_at"})
            if state == "active" and not row["activated_at"]:
                profile_errors.append({"profile_id": profile_id, "error": "activated_at"})
            if state == "retired" and not row["retired_at"]:
                profile_errors.append({"profile_id": profile_id, "error": "retired_at"})
            if row["payload_pruned_at"] and (state not in {"retired", "failed"} or int(committed) != 0):
                profile_errors.append({"profile_id": profile_id, "error": "payload_pruned_at"})
    # The active pair, compared app-side. The cross-scope JOIN this replaces could not survive the
    # typed surface (it names two tables and correlates them), and the comparison it performed is
    # exactly the field-by-field equality below, over the same six identity fields.
    active = {
        scope: vector_store.profile_read("code-vectors", scope=scope, state="active")["profiles"]
        for scope in ("file", "chunk")
    }
    active_counts = [len(active["file"]), len(active["chunk"])]
    if (active_counts[0] == 1) != (active_counts[1] == 1):
        profile_errors.append({"error": "active_scope_pair", "counts": active_counts})
    if active["file"] and active["chunk"]:
        file_active, chunk_active = active["file"][0], active["chunk"][0]
        if any(file_active[name] != chunk_active[name] for name in (
            "generator_id", "generator_revision", "dimensions", "storage_type", "distance_metric",
        )):
            profile_errors.append({
                "error": "active_scope_compatibility",
                "file_profile_id": file_active["profile_id"],
                "chunk_profile_id": chunk_active["profile_id"],
            })
    results.append(_invariant("verification_code_profile_payloads", profile_errors))

    build_errors = []
    build = vector_store.build_state("code-vectors")["control"]
    if build and ((build["state"] in _ACTIVE_BUILD_STATES)
                  != bool(build["lease_token"] and build["heartbeat_at"] and build["lease_expires_at"])):
        build_errors.append({"state": build["state"], "error": "lease_shape"})
    if build and build["state"] in _ACTIVE_BUILD_STATES:
        if (control_facts["revision"] is None
                or int(build["fenced_inventory_revision"]) != control_facts["revision"]):
            build_errors.append({"state": build["state"], "error": "inventory_fence"})
    results.append(_invariant("verification_code_build_lease", build_errors))

    capacity_errors = []
    for page in vector_store.iter_integrity_facts("code-vectors", fact="capacity_projection"):
        for row in page:
            eligible = int(row["eligible_vector_count"])
            remaining = int(row["remaining_vector_count"])
            per_vector = int(row["effective_bytes_per_vector"])
            remaining_bytes = int(row["projected_remaining_payload_bytes"])
            growth = int(row["projected_filesystem_growth_bytes"])
            required = int(row["required_free_bytes"])
            valid = (
                eligible == int(row["eligible_file_vector_count"]) + int(row["eligible_chunk_vector_count"])
                and remaining == eligible - int(row["committed_target_vector_count"])
                and int(row["projected_persistent_bytes"]) == eligible * per_vector
                and remaining_bytes == remaining * per_vector
                and growth == max(0, remaining_bytes - int(row["reusable_page_bytes"]))
                and required == growth + int(row["peak_transient_bytes"])
                and int(row["projected_remaining_bytes"]) == int(row["available_free_bytes"]) - required
            )
            if not valid:
                capacity_errors.append({"storage_layout_id": row["storage_layout_id"]})
    results.append(_invariant("verification_code_capacity_arithmetic", capacity_errors))
    return results
