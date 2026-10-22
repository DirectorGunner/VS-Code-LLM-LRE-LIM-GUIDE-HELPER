"""Exact-profile code-vector cosine search and optional ephemeral Qwen reranking."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from kaizen_components.language_text import word
from .embedding import (
    QUERY_PROMPT,
    QwenEmbeddingRuntime,
    resolve_embedding_model_path,
    source_path,
)
from .model_runtime import (
    ATTENTION_IMPLEMENTATION,
    DEFAULT_RERANKER_BATCH_SIZE,
    MODEL_CONTEXT_LIMIT,
    RERANKER_BATCH_TOKEN_BUDGET,
    embedding_dimensions,
    model_id,
)
from .reranker import QwenRerankerRuntime, resolve_reranker_model_path
from ..db import read_retry
from ..denials import KaizenDenied


def _active_embedding_profiles() -> tuple[dict[str, Any], dict[str, Any]]:
    """The one active file/line profile pair, proven compatible and fully covered.

    Reads through the typed ``vector/profile-read`` operation: the profile row
    carries its own payload count, so the coverage check below costs no second round trip and cannot
    disagree with the row it is checking: the count and the expectation come from one read.
    """
    from .. import vector_store

    def read() -> tuple[dict[str, Any], dict[str, Any]]:
        result = []
        for scope in ("file", "chunk"):
            rows = vector_store.profile_read(
                "code-vectors", scope=scope, state="active")["profiles"]
            if not rows:
                raise KaizenDenied(
                    "DENIED_CODE_VECTOR_ACTIVE_PROFILE_UNAVAILABLE",
                    {"scope": scope, "required_action": word('runtime.code_vectors.required_action.build_validate_promote_default')},
                    exit_code=2,
                )
            profile = dict(rows[0])
            try:
                config = json.loads(str(profile["generator_config_json"]))
            except (TypeError, ValueError) as error:
                raise KaizenDenied(
                    "DENIED_CODE_VECTOR_PROFILE_INCOMPATIBLE",
                    {"profile_id": profile["profile_id"], "required_action": word('runtime.code_vectors.required_action.repair_canonical_profile_configuration')},
                    exit_code=2,
                ) from error
            required_config = {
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
            expected_context = "whole-file-v1" if scope == "file" else "target-source-only-v1"
            if (
                profile["generator_id"] != model_id("embedding")
                or profile["dimensions"] != embedding_dimensions()
                or profile["storage_type"] != "float32"
                or profile["context_policy"] != expected_context
                or any(config.get(key) != value for key, value in required_config.items())
            ):
                raise KaizenDenied(
                    "DENIED_CODE_VECTOR_PROFILE_INCOMPATIBLE",
                    {"profile_id": profile["profile_id"], "required_action": word('runtime.code_vectors.required_action.select_supported_exact_profile')},
                    exit_code=2,
                )
            profile["max_tokens"] = int(config["max_tokens"])
            # The payload count the typed read returned for this profile's own storage type, which
            # the compatibility check above has already fixed at float32.
            actual = int(profile["payload_rows"])
            if not profile["expected_vector_count"] == profile["committed_vector_count"] == actual:
                raise KaizenDenied(
                    "DENIED_CODE_VECTOR_COVERAGE_INCOMPLETE",
                    {
                        "profile_id": profile["profile_id"],
                        "expected": profile["expected_vector_count"],
                        "committed": profile["committed_vector_count"],
                        "actual": actual,
                        "required_action": word('runtime.code_vectors.required_action.run_manage_vector_rebuild'),
                    },
                    exit_code=2,
                )
            result.append(profile)
        compatible = ("generator_id", "generator_revision", "dimensions", "storage_type")
        if any(result[0][name] != result[1][name] for name in compatible):
            raise KaizenDenied(
                "DENIED_CODE_VECTOR_PROFILE_INCOMPATIBLE",
                {"required_action": word('runtime.code_vectors.required_action.repair_promote_compatible_file')},
                exit_code=2,
            )
        return result[0], result[1]

    profiles = read()
    current_revision = int(read_retry(lambda conn: conn.execute(
        "SELECT inventory_revision FROM verification_code_inventory_state WHERE state_id=1"
    ).fetchone())[0])
    for profile in profiles:
        if int(profile["validated_inventory_revision"] or -1) != current_revision:
            raise KaizenDenied(
                "DENIED_CODE_VECTOR_INVENTORY_FENCE_CHANGED",
                {
                    "profile_id": profile["profile_id"],
                    "validated_inventory_revision": profile["validated_inventory_revision"],
                    "current_inventory_revision": current_revision,
                    "required_action": word('runtime.code_vectors.required_action.rerun_verify_audit_lint_codebase_check'),
                },
                exit_code=2,
            )
    return profiles


def _active_reranker_profile() -> dict[str, Any]:
    columns = (
        "profile_id,generator_id,generator_revision,generator_config_json,"
        "default_candidate_count,maximum_candidate_count,default_result_count,"
        "preceding_line_count,following_line_count,query_token_limit,pair_token_limit"
    )
    row = read_retry(lambda conn: conn.execute(
        f"SELECT {columns} FROM code_vector_reranker_profiles WHERE state='active'"
    ).fetchone())
    if not row:
        raise KaizenDenied(
            "DENIED_CODE_VECTOR_RERANKER_PROFILE_UNAVAILABLE",
            {
                "required_action": (
                    word('runtime.code_vectors.required_action.activate_exact_selected_profile', reranker=model_id('reranker'))
                )
            },
            exit_code=2,
        )
    profile: dict[str, Any] = dict(zip(columns.split(","), row))
    try:
        config = json.loads(str(profile["generator_config_json"]))
    except (TypeError, ValueError) as error:
        raise KaizenDenied(
            "DENIED_CODE_VECTOR_PROFILE_INCOMPATIBLE",
            {"profile_id": profile["profile_id"], "required_action": word('runtime.code_vectors.required_action.repair_canonical_reranker_profile')},
            exit_code=2,
        ) from error
    required = {
        "attention_implementation": ATTENTION_IMPLEMENTATION,
        "batch_policy": "length-descending-padded-token-budget-v1",
        "batch_token_budget": RERANKER_BATCH_TOKEN_BUDGET,
        "checkpoint_precision": "native-model-config",
        "context_mode": "full-selected-profile",
        "logits_to_keep": 1,
        "maximum_batch_size": DEFAULT_RERANKER_BATCH_SIZE,
        "offload": "none",
        "pair_token_limit": MODEL_CONTEXT_LIMIT,
        "quantization": "none",
        "query_token_limit": MODEL_CONTEXT_LIMIT,
        "score_precision": "float32",
        "use_cache": False,
    }
    if (
        profile["generator_id"] != model_id("reranker")
        or int(profile["query_token_limit"]) != MODEL_CONTEXT_LIMIT
        or int(profile["pair_token_limit"]) != MODEL_CONTEXT_LIMIT
        or any(config.get(key) != value for key, value in required.items())
    ):
        raise KaizenDenied(
            "DENIED_CODE_VECTOR_PROFILE_INCOMPATIBLE",
            {
                "profile_id": profile["profile_id"],
                "required_action": word('runtime.code_vectors.required_action.activate_full_context_checkpoint'),
            },
            exit_code=2,
        )
    profile["generator_config"] = config
    return profile


def _filters(*, directory: str | None, extension: str | None) -> tuple[str, list[object]]:
    clauses: list[str] = []
    parameters: list[object] = []
    if directory:
        normalized = directory.replace("\\", "/").strip("/")
        clauses.append("(d.path=? OR d.path LIKE ?)")
        parameters.extend((normalized, normalized + "/%"))
    if extension:
        normalized_extension = extension if extension.startswith(".") else "." + extension
        if not normalized_extension[1:].isalnum():
            raise KaizenDenied("DENIED_CODE_VECTOR_SEARCH_FILTER", {"required_action": word('runtime.code_vectors.required_action.pass_alphanumeric_extension')}, exit_code=2)
        clauses.append("lower(f.filename) LIKE ?")
        parameters.append("%" + normalized_extension.casefold())
    return (" AND " + " AND ".join(clauses) if clauses else ""), parameters


def _semantic_results(
    *,
    file_profile: dict[str, Any],
    chunk_profile: dict[str, Any],
    vector: list[float],
    scope: str,
    count: int,
    directory: str | None,
    extension: str | None,
) -> dict[str, list[dict[str, Any]]]:
    """Rank inside the code-vectors funnel, then hydrate + filter against the control-DB
    inventory. Filters apply at hydration, so the funnel is over-fetched (up to its 256-row cap) to
    keep filtered result sets full; a heavily filtered giant corpus may underfill, widen filters."""
    from .. import vector_store
    from .shard_schema import pack_f32

    probe = pack_f32(vector)
    fetch = min(max(count * 4, 64), 256)

    ranked_files: list[dict[str, Any]] = []
    ranked_chunks: list[dict[str, Any]] = []
    if scope in {"file", "both"}:
        ranked_files = vector_store.search(
            "code-vectors", vector=probe, limit=fetch, scope="file", storage="float32",
            profile_key=file_profile["profile_key"],
        )
    if scope in {"chunk", "both"}:
        ranked_chunks = vector_store.search(
            "code-vectors", vector=probe, limit=fetch, scope="chunk", storage="float32",
            profile_key=chunk_profile["profile_key"],
        )
    # A chunk hit carries an id and a distance. Its span and its file come from the shard's own
    # registry, because that is where a block's identity lives; the path and the file hash then come
    # from control, which is where a file's identity lives. Neither plane can answer alone.
    chunk_rows = vector_store.chunks_by_id(
        "code-vectors", [int(entry["id"]) for entry in ranked_chunks]) if ranked_chunks else {}

    def read(conn: Any) -> dict[str, list[dict[str, Any]]]:
        result: dict[str, list[dict[str, Any]]] = {"files": [], "chunks": []}
        where, params = _filters(directory=directory, extension=extension)
        if ranked_files:
            distance_by_id = {int(e["id"]): e["distance"] for e in ranked_files}
            placeholders = ",".join("?" for _ in distance_by_id)
            rows = conn.execute(
                "SELECT d.path,f.filename,f.file_id,f.content_sha256 "
                "FROM verification_code_files f "
                "JOIN verification_code_directories d ON d.directory_id=f.directory_id "
                f"WHERE f.file_id IN ({placeholders})" + where,
                (*distance_by_id.keys(), *params),
            ).fetchall()
            hydrated = sorted(
                ({"path": row[0] or ".", "filename": row[1], "file_id": row[2], "file_sha256": row[3],
                  "cosine_distance": distance_by_id[row[2]]} for row in rows),
                key=lambda e: (e["cosine_distance"], e["path"], e["filename"], e["file_id"]),
            )
            result["files"] = hydrated[:count]
        if chunk_rows:
            distance_by_id = {int(e["id"]): e["distance"] for e in ranked_chunks}
            by_file: dict[int, list[dict[str, Any]]] = {}
            for chunk_id, chunk in chunk_rows.items():
                by_file.setdefault(int(chunk["file_id"]), []).append(chunk)
            placeholders = ",".join("?" for _ in by_file)
            rows = conn.execute(
                "SELECT d.path,f.filename,f.file_id,f.content_sha256 "
                "FROM verification_code_files f "
                "JOIN verification_code_directories d ON d.directory_id=f.directory_id "
                f"WHERE f.file_id IN ({placeholders})" + where,
                (*by_file.keys(), *params),
            ).fetchall()
            hydrated = sorted(
                ({"path": row[0] or ".", "filename": row[1], "file_id": row[2],
                  "chunk_id": int(chunk["chunk_id"]), "start_line": int(chunk["start_line"]),
                  "end_line": int(chunk["end_line"]), "chunk_sha256": str(chunk["chunk_sha256"]),
                  "file_sha256": row[3],
                  "cosine_distance": distance_by_id[int(chunk["chunk_id"])]}
                 for row in rows for chunk in by_file[int(row[2])]),
                key=lambda e: (e["cosine_distance"], e["path"], e["filename"], e["start_line"],
                               e["chunk_id"]),
            )
            result["chunks"] = hydrated[:count]
        return result
    return read_retry(read)


def _hydrate_candidates(workspace: Path, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    cache: dict[str, tuple[bytes, list[str]]] = {}
    hydrated: list[dict[str, Any]] = []
    for row in rows:
        path = str(row["path"])
        relative = f"{path}/{row['filename']}" if path != "." else str(row["filename"])
        if relative not in cache:
            raw = source_path(workspace, relative).read_bytes()
            if hashlib.sha256(raw).hexdigest() != row["file_sha256"]:
                raise KaizenDenied(
                    "DENIED_CODE_VECTOR_SOURCE_CHANGED",
                    {"path": relative, "required_action": word('runtime.code_vectors.required_action.rerun_verify_audit_lint_codebase')},
                    exit_code=2,
                )
            try:
                lines = [line.decode("utf-8") for line in raw.splitlines()]
            except UnicodeDecodeError as error:
                raise KaizenDenied(
                    "DENIED_CODE_VECTOR_SOURCE_ENCODING",
                    {"path": relative, "required_action": word('runtime.code_vectors.required_action.encode_utf_rerun_verify')},
                    exit_code=2,
                ) from error
            cache[relative] = (raw, lines)
        lines = cache[relative][1]
        start, end = int(row["start_line"]), int(row["end_line"])
        block = "\n".join(lines[start - 1:end])
        if hashlib.sha256(block.encode("utf-8")).hexdigest() != row["chunk_sha256"]:
            raise KaizenDenied("DENIED_CODE_VECTOR_SOURCE_CHANGED", {"path": relative, "required_action": word('runtime.code_vectors.required_action.rerun_verify_audit_lint')}, exit_code=2)
        hydrated.append({
            **row,
            "relative_file": relative,
            "language": Path(str(row["filename"])).suffix.casefold() or "extensionless",
            "target_text": block,
            "source_lines": lines,
            "target_index": start - 1,
        })
    return hydrated


def _verify_file_results(workspace: Path, rows: list[dict[str, Any]]) -> None:
    for row in rows:
        path = str(row["path"])
        relative = f"{path}/{row['filename']}" if path != "." else str(row["filename"])
        raw = source_path(workspace, relative).read_bytes()
        if hashlib.sha256(raw).hexdigest() != row["file_sha256"]:
            raise KaizenDenied(
                "DENIED_CODE_VECTOR_SOURCE_CHANGED",
                {"path": relative, "required_action": word('runtime.code_vectors.required_action.rerun_verify_audit_lint_codebase')},
                exit_code=2,
            )


def _candidate_document(candidate: dict[str, Any], before: int, after: int) -> str:
    """The chunk itself, plus the surrounding lines that still fit, numbered as in the file.

    The block is the target, so the window grows outward from its whole span rather than from one
    line: shrinking it to fit a pair limit trims the context around the block, never the block.
    """
    lines = candidate["source_lines"]
    first, last = int(candidate["start_line"]), int(candidate["end_line"])
    start, stop = max(0, first - 1 - before), min(len(lines), last + after)
    numbered = "\n".join(f"{line_no + 1}: {lines[line_no]}" for line_no in range(start, stop))
    return (
        f"Path: {candidate['path']}\nFilename: {candidate['filename']}\n"
        f"Language: {candidate['language']}\nTarget lines: {first}-{last}\nSource:\n{numbered}"
    )


def _bounded_document(
    runtime: QwenRerankerRuntime,
    query: str,
    candidate: dict[str, Any],
    *,
    before: int,
    after: int,
    pair_limit: int,
) -> str:
    while True:
        document = _candidate_document(candidate, before, after)
        if runtime.token_count(query, document) <= pair_limit:
            return document
        if before == 0 and after == 0:
            raise KaizenDenied(
                "DENIED_CODE_VECTOR_RERANKER_PAIR_LIMIT",
                {"chunk_id": candidate["chunk_id"], "required_action": word('runtime.code_vectors.required_action.shorten_query_refactor_oversized')},
                exit_code=2,
            )
        if before >= after and before:
            before -= 1
        elif after:
            after -= 1


def search(
    *,
    workspace: Path,
    query: str,
    mode: str = "reranked",
    scope: str = "chunk",
    limit: int = 20,
    candidate_limit: int = 128,
    model_path: str | None = None,
    reranker_path: str | None = None,
    directory: str | None = None,
    extension: str | None = None,
) -> dict[str, object]:
    """Run exact compatible-profile semantic search and optional ephemeral chunk reranking."""

    if not query.strip():
        raise KaizenDenied("DENIED_QUERY_REQUIRED", {"required_action": word('runtime.code_vectors.required_action.pass_query')}, exit_code=2)
    if mode not in {"semantic", "reranked"} or scope not in {"file", "chunk", "both"}:
        raise KaizenDenied("DENIED_CODE_VECTOR_SEARCH_MODE", {"required_action": word('runtime.code_vectors.required_action.use_semantic_reranked_file')}, exit_code=2)
    if mode == "reranked" and scope == "file":
        raise KaizenDenied(
            "DENIED_CODE_VECTOR_SEARCH_MODE",
            {"required_action": word('runtime.code_vectors.required_action.file_search_semantic_set')},
            exit_code=2,
        )
    if not 1 <= limit <= 256 or not limit <= candidate_limit <= 256:
        raise KaizenDenied("DENIED_CODE_VECTOR_SEARCH_LIMIT", {"required_action": word('runtime.code_vectors.required_action.require_limit_candidate')}, exit_code=2)
    file_profile, chunk_profile = _active_embedding_profiles()
    reranker_profile: dict[str, Any] | None = None
    if mode == "reranked":
        reranker_profile = _active_reranker_profile()
        if candidate_limit > int(reranker_profile["maximum_candidate_count"]):
            raise KaizenDenied(
                "DENIED_CODE_VECTOR_SEARCH_LIMIT",
                {
                    "maximum_candidate_count": reranker_profile["maximum_candidate_count"],
                    "required_action": word('runtime.code_vectors.required_action.reduce_candidate_limit'),
                },
                exit_code=2,
            )
    revision = str(chunk_profile["generator_revision"])
    embedder = QwenEmbeddingRuntime(resolve_embedding_model_path(revision, model_path))
    try:
        embedding_limit = int(chunk_profile["max_tokens"])
        if embedder.token_count(QUERY_PROMPT + query) > embedding_limit:
            raise KaizenDenied(
                "DENIED_CODE_VECTOR_QUERY_TOKEN_LIMIT",
                {"limit": embedding_limit, "required_action": word('runtime.code_vectors.required_action.shorten_query')},
                exit_code=2,
            )
        query_vector = embedder.embed([query], query=True, batch_size=1)[0]
        candidates = _semantic_results(
            file_profile=file_profile,
            chunk_profile=chunk_profile,
            vector=query_vector,
            scope=scope,
            count=candidate_limit if mode == "reranked" and scope in {"chunk", "both"} else limit,
            directory=directory,
            extension=extension,
        )
    finally:
        embedder.close()
    candidates["files"] = candidates["files"][:limit]
    _verify_file_results(workspace, candidates["files"])
    if mode == "semantic":
        hydrated = _hydrate_candidates(workspace, candidates["chunks"][:limit])
        for row in hydrated:
            row.pop("source_lines", None)
            row.pop("target_index", None)
        candidates["chunks"] = hydrated
        return {"status": "OK", "mode": mode, "scope": scope, "file_results": candidates["files"], "chunk_results": candidates["chunks"]}
    profile = reranker_profile
    assert profile is not None
    reranker = QwenRerankerRuntime(
        resolve_reranker_model_path(str(profile["generator_revision"]), reranker_path)
    )
    try:
        if reranker.query_token_count(query) > int(profile["query_token_limit"]):
            raise KaizenDenied(
                "DENIED_CODE_VECTOR_QUERY_TOKEN_LIMIT",
                {"limit": profile["query_token_limit"], "required_action": word('runtime.code_vectors.required_action.shorten_query')},
                exit_code=2,
            )
        hydrated = _hydrate_candidates(workspace, candidates["chunks"])
        documents = [
            _bounded_document(
                reranker,
                query,
                candidate,
                before=int(profile["preceding_line_count"]),
                after=int(profile["following_line_count"]),
                pair_limit=int(profile["pair_token_limit"]),
            )
            for candidate in hydrated
        ]
        config = profile["generator_config"]
        assert isinstance(config, dict)
        scores = reranker.score(
            query,
            documents,
            maximum_batch_size=int(config["maximum_batch_size"]),
            padded_token_budget=int(config["batch_token_budget"]),
            context_limit=int(profile["pair_token_limit"]),
        )
    finally:
        reranker.close()
    ranked = sorted(
        ({**candidate, "reranker_score": score} for candidate, score in zip(hydrated, scores)),
        key=lambda row: (
            -float(row["reranker_score"]),
            float(row["cosine_distance"]),
            str(row["path"]).encode("utf-8"),
            int(row["start_line"]),
            int(row["chunk_id"]),
        ),
    )
    for row in ranked:
        row.pop("source_lines", None)
        row.pop("target_index", None)
    return {
        "status": "OK",
        "mode": mode,
        "scope": scope,
        "reranker_profile_id": profile["profile_id"],
        "file_results": candidates["files"],
        "chunk_results": ranked[:limit],
    }
