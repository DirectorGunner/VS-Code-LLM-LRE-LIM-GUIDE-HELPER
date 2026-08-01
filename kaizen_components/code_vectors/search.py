"""Exact-profile Q12 cosine search and optional ephemeral Qwen reranking."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from .embedding import (
    QUERY_PROMPT,
    QwenEmbeddingRuntime,
    resolve_embedding_model_path,
    source_path,
)
from .model_runtime import (
    ATTENTION_IMPLEMENTATION,
    DEFAULT_RERANKER_BATCH_SIZE,
    EMBEDDING_DIMENSIONS,
    MODEL_CONTEXT_LIMIT,
    RERANKER_BATCH_TOKEN_BUDGET,
)
from .profiles import DEFAULT_EMBEDDING_MODEL, DEFAULT_RERANKER_MODEL
from .reranker import QwenRerankerRuntime, resolve_reranker_model_path
from ..db import read_retry
from ..denials import KaizenDenied


def _active_embedding_profiles() -> tuple[dict[str, object], dict[str, object]]:
    """The one active file/line profile pair, proven compatible and fully covered.

    Reads through the typed ``vector/profile-read`` operation (plan task 6.1): the profile row
    carries its own payload count, so the coverage check below costs no second round trip and cannot
    disagree with the row it is checking — the count and the expectation come from one read.
    """
    from .. import vector_store

    def read() -> tuple[dict[str, object], dict[str, object]]:
        result = []
        for scope in ("file", "line"):
            rows = vector_store.profile_read(
                "code-vectors", scope=scope, state="active")["profiles"]
            if not rows:
                raise KaizenDenied(
                    "DENIED_Q12_ACTIVE_PROFILE_UNAVAILABLE",
                    {"scope": scope, "required_action": "build, validate, and promote the default vector profiles"},
                    exit_code=2,
                )
            profile = dict(rows[0])
            try:
                config = json.loads(str(profile["generator_config_json"]))
            except (TypeError, ValueError) as error:
                raise KaizenDenied(
                    "DENIED_Q12_PROFILE_INCOMPATIBLE",
                    {"profile_id": profile["profile_id"], "required_action": "repair the canonical profile configuration"},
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
                profile["generator_id"] != DEFAULT_EMBEDDING_MODEL
                or profile["dimensions"] != EMBEDDING_DIMENSIONS
                or profile["storage_type"] != "float32"
                or profile["context_policy"] != expected_context
                or any(config.get(key) != value for key, value in required_config.items())
            ):
                raise KaizenDenied(
                    "DENIED_Q12_PROFILE_INCOMPATIBLE",
                    {"profile_id": profile["profile_id"], "required_action": "select a supported exact profile"},
                    exit_code=2,
                )
            profile["max_tokens"] = int(config["max_tokens"])
            # The payload count the typed read returned for this profile's own storage type, which
            # the compatibility check above has already fixed at float32.
            actual = int(profile["payload_rows"])
            if not profile["expected_vector_count"] == profile["committed_vector_count"] == actual:
                raise KaizenDenied(
                    "DENIED_Q12_VECTOR_COVERAGE_INCOMPLETE",
                    {
                        "profile_id": profile["profile_id"],
                        "expected": profile["expected_vector_count"],
                        "committed": profile["committed_vector_count"],
                        "actual": actual,
                        "required_action": "run Q12 --action vector-update",
                    },
                    exit_code=2,
                )
            result.append(profile)
        compatible = ("generator_id", "generator_revision", "dimensions", "storage_type")
        if any(result[0][name] != result[1][name] for name in compatible):
            raise KaizenDenied(
                "DENIED_Q12_PROFILE_INCOMPATIBLE",
                {"required_action": "repair and promote one compatible file/line profile pair"},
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
                "DENIED_Q12_INVENTORY_FENCE_CHANGED",
                {
                    "profile_id": profile["profile_id"],
                    "validated_inventory_revision": profile["validated_inventory_revision"],
                    "current_inventory_revision": current_revision,
                    "required_action": "rerun Q11, rebuild complete Q12 coverage, and promote it",
                },
                exit_code=2,
            )
    return profiles


def _active_reranker_profile() -> dict[str, object]:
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
            "DENIED_Q12_RERANKER_PROFILE_UNAVAILABLE",
            {"required_action": "activate the exact selected Qwen3-Reranker-8B profile or use --search-mode semantic"},
            exit_code=2,
        )
    profile = dict(zip(columns.split(","), row))
    try:
        config = json.loads(str(profile["generator_config_json"]))
    except (TypeError, ValueError) as error:
        raise KaizenDenied(
            "DENIED_Q12_PROFILE_INCOMPATIBLE",
            {"profile_id": profile["profile_id"], "required_action": "repair the canonical reranker profile"},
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
        profile["generator_id"] != DEFAULT_RERANKER_MODEL
        or int(profile["query_token_limit"]) != MODEL_CONTEXT_LIMIT
        or int(profile["pair_token_limit"]) != MODEL_CONTEXT_LIMIT
        or any(config.get(key) != value for key, value in required.items())
    ):
        raise KaizenDenied(
            "DENIED_Q12_PROFILE_INCOMPATIBLE",
            {
                "profile_id": profile["profile_id"],
                "required_action": "activate the full-context checkpoint-native Float32-score reranker profile",
            },
            exit_code=2,
        )
    profile["generator_config"] = config
    return profile


def _filters(
    *,
    directory: str | None,
    extension: str | None,
    line_kind: str | None,
    line: bool,
) -> tuple[str, list[object]]:
    clauses: list[str] = []
    parameters: list[object] = []
    if directory:
        normalized = directory.replace("\\", "/").strip("/")
        clauses.append("(d.path=? OR d.path LIKE ?)")
        parameters.extend((normalized, normalized + "/%"))
    if extension:
        normalized_extension = extension if extension.startswith(".") else "." + extension
        if not normalized_extension[1:].isalnum():
            raise KaizenDenied("DENIED_Q12_SEARCH_FILTER", {"required_action": "pass one alphanumeric extension"}, exit_code=2)
        clauses.append("lower(f.filename) LIKE ?")
        parameters.append("%" + normalized_extension.casefold())
    if line_kind:
        if not line:
            raise KaizenDenied("DENIED_Q12_SEARCH_FILTER", {"required_action": "line-kind applies only to line search"}, exit_code=2)
        mapping = {
            "code": "l.is_code=1 AND l.is_comment_docstring=0",
            "comment": "l.is_code=0 AND l.is_comment_docstring=1",
            "mixed": "l.is_code=1 AND l.is_comment_docstring=1",
        }
        if line_kind not in mapping:
            raise KaizenDenied("DENIED_Q12_SEARCH_FILTER", {"required_action": "use line-kind code, comment, or mixed"}, exit_code=2)
        clauses.append(mapping[line_kind])
    return (" AND " + " AND ".join(clauses) if clauses else ""), parameters


def _semantic_results(
    *,
    file_profile: dict[str, object],
    line_profile: dict[str, object],
    vector: list[float],
    scope: str,
    count: int,
    directory: str | None,
    extension: str | None,
    line_kind: str | None,
) -> dict[str, list[dict[str, object]]]:
    """Rank inside the code-vectors funnel (ARC-054), then hydrate + filter against the control-DB
    inventory. Filters apply at hydration, so the funnel is over-fetched (up to its 256-row cap) to
    keep filtered result sets full; a heavily filtered giant corpus may underfill -- widen filters."""
    from .. import vector_store
    from .shard_schema import pack_f32

    probe = pack_f32(vector)
    fetch = min(max(count * 4, 64), 256)

    ranked_files: list[dict[str, object]] = []
    ranked_lines: list[dict[str, object]] = []
    if scope in {"file", "both"}:
        ranked_files = vector_store.search(
            "code-vectors", vector=probe, limit=fetch, scope="file", storage="float32",
            profile_key=file_profile["profile_key"],
        )
    if scope in {"line", "both"}:
        ranked_lines = vector_store.search(
            "code-vectors", vector=probe, limit=fetch, scope="line", storage="float32",
            profile_key=line_profile["profile_key"],
        )

    def read(conn: Any) -> dict[str, list[dict[str, object]]]:
        result: dict[str, list[dict[str, object]]] = {"files": [], "lines": []}
        if ranked_files:
            distance_by_id = {int(e["id"]): e["distance"] for e in ranked_files}
            where, params = _filters(directory=directory, extension=extension, line_kind=None, line=False)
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
        if ranked_lines:
            distance_by_id = {int(e["id"]): e["distance"] for e in ranked_lines}
            where, params = _filters(directory=directory, extension=extension, line_kind=line_kind, line=True)
            placeholders = ",".join("?" for _ in distance_by_id)
            rows = conn.execute(
                "SELECT d.path,f.filename,f.file_id,l.line_id,l.line_number,l.content_sha256,f.content_sha256 "
                "FROM verification_code_lines l "
                "JOIN verification_code_files f ON f.file_id=l.file_id "
                "JOIN verification_code_directories d ON d.directory_id=f.directory_id "
                f"WHERE l.line_id IN ({placeholders})" + where,
                (*distance_by_id.keys(), *params),
            ).fetchall()
            hydrated = sorted(
                ({"path": row[0] or ".", "filename": row[1], "file_id": row[2], "line_id": row[3],
                  "line_number": row[4], "line_sha256": row[5], "file_sha256": row[6],
                  "cosine_distance": distance_by_id[row[3]]} for row in rows),
                key=lambda e: (e["cosine_distance"], e["path"], e["filename"], e["line_number"], e["line_id"]),
            )
            result["lines"] = hydrated[:count]
        return result
    return read_retry(read)


def _hydrate_candidates(devroot: Path, rows: list[dict[str, object]]) -> list[dict[str, object]]:
    cache: dict[str, tuple[bytes, list[str]]] = {}
    hydrated: list[dict[str, object]] = []
    for row in rows:
        path = str(row["path"])
        relative = f"{path}/{row['filename']}" if path != "." else str(row["filename"])
        if relative not in cache:
            raw = source_path(devroot, relative).read_bytes()
            if hashlib.sha256(raw).hexdigest() != row["file_sha256"]:
                raise KaizenDenied(
                    "DENIED_Q12_SOURCE_CHANGED",
                    {"path": relative, "required_action": "rerun Q11 audit before search"},
                    exit_code=2,
                )
            try:
                lines = [line.decode("utf-8") for line in raw.splitlines()]
            except UnicodeDecodeError as error:
                raise KaizenDenied(
                    "DENIED_Q12_SOURCE_ENCODING",
                    {"path": relative, "required_action": "re-encode as UTF-8 and rerun Q11 audit"},
                    exit_code=2,
                ) from error
            cache[relative] = (raw, lines)
        lines = cache[relative][1]
        index = int(row["line_number"]) - 1
        target = lines[index]
        if hashlib.sha256(target.encode("utf-8")).hexdigest() != row["line_sha256"]:
            raise KaizenDenied("DENIED_Q12_SOURCE_CHANGED", {"path": relative, "required_action": "rerun Q11 audit"}, exit_code=2)
        hydrated.append({
            **row,
            "relative_file": relative,
            "language": Path(str(row["filename"])).suffix.casefold() or "extensionless",
            "target_text": target,
            "source_lines": lines,
            "target_index": index,
        })
    return hydrated


def _verify_file_results(devroot: Path, rows: list[dict[str, object]]) -> None:
    for row in rows:
        path = str(row["path"])
        relative = f"{path}/{row['filename']}" if path != "." else str(row["filename"])
        raw = source_path(devroot, relative).read_bytes()
        if hashlib.sha256(raw).hexdigest() != row["file_sha256"]:
            raise KaizenDenied(
                "DENIED_Q12_SOURCE_CHANGED",
                {"path": relative, "required_action": "rerun Q11 audit before search"},
                exit_code=2,
            )


def _candidate_document(candidate: dict[str, object], before: int, after: int) -> str:
    lines = candidate["source_lines"]
    index = int(candidate["target_index"])
    start, stop = max(0, index - before), min(len(lines), index + after + 1)
    numbered = "\n".join(f"{line_no + 1}: {lines[line_no]}" for line_no in range(start, stop))
    return (
        f"Path: {candidate['path']}\nFilename: {candidate['filename']}\n"
        f"Language: {candidate['language']}\nTarget line: {index + 1}\nSource:\n{numbered}"
    )


def _bounded_document(
    runtime: QwenRerankerRuntime,
    query: str,
    candidate: dict[str, object],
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
                "DENIED_Q12_RERANKER_PAIR_LIMIT",
                {"line_id": candidate["line_id"], "required_action": "shorten the query or refactor the oversized target line"},
                exit_code=2,
            )
        if before >= after and before:
            before -= 1
        elif after:
            after -= 1


def search(
    *,
    devroot: Path,
    query: str,
    mode: str = "reranked",
    scope: str = "line",
    limit: int = 20,
    candidate_limit: int = 128,
    model_path: str | None = None,
    reranker_path: str | None = None,
    directory: str | None = None,
    extension: str | None = None,
    line_kind: str | None = None,
) -> dict[str, object]:
    """Run exact compatible-profile semantic search and optional ephemeral line reranking."""

    if not query.strip():
        raise KaizenDenied("DENIED_QUERY_REQUIRED", {"required_action": "pass --query"}, exit_code=2)
    if mode not in {"semantic", "reranked"} or scope not in {"file", "line", "both"}:
        raise KaizenDenied("DENIED_Q12_SEARCH_MODE", {"required_action": "use semantic|reranked and file|line|both"}, exit_code=2)
    if mode == "reranked" and scope == "file":
        raise KaizenDenied(
            "DENIED_Q12_SEARCH_MODE",
            {"required_action": "file search is semantic-only in v1; use --search-mode semantic"},
            exit_code=2,
        )
    if not 1 <= limit <= 256 or not limit <= candidate_limit <= 256:
        raise KaizenDenied("DENIED_Q12_SEARCH_LIMIT", {"required_action": "require 1 <= limit <= candidate-limit <= 256"}, exit_code=2)
    file_profile, line_profile = _active_embedding_profiles()
    reranker_profile: dict[str, object] | None = None
    if mode == "reranked":
        reranker_profile = _active_reranker_profile()
        if candidate_limit > int(reranker_profile["maximum_candidate_count"]):
            raise KaizenDenied(
                "DENIED_Q12_SEARCH_LIMIT",
                {
                    "maximum_candidate_count": reranker_profile["maximum_candidate_count"],
                    "required_action": "reduce --candidate-limit",
                },
                exit_code=2,
            )
    revision = str(line_profile["generator_revision"])
    embedder = QwenEmbeddingRuntime(resolve_embedding_model_path(devroot, revision, model_path))
    try:
        embedding_limit = int(line_profile["max_tokens"])
        if embedder.token_count(QUERY_PROMPT + query) > embedding_limit:
            raise KaizenDenied(
                "DENIED_Q12_QUERY_TOKEN_LIMIT",
                {"limit": embedding_limit, "required_action": "shorten the query"},
                exit_code=2,
            )
        query_vector = embedder.embed([query], query=True, batch_size=1)[0]
        candidates = _semantic_results(
            file_profile=file_profile,
            line_profile=line_profile,
            vector=query_vector,
            scope=scope,
            count=candidate_limit if mode == "reranked" and scope in {"line", "both"} else limit,
            directory=directory,
            extension=extension,
            line_kind=line_kind,
        )
    finally:
        embedder.close()
    candidates["files"] = candidates["files"][:limit]
    _verify_file_results(devroot, candidates["files"])
    if mode == "semantic":
        hydrated = _hydrate_candidates(devroot, candidates["lines"][:limit])
        for row in hydrated:
            row.pop("source_lines", None)
            row.pop("target_index", None)
        candidates["lines"] = hydrated
        return {"status": "OK", "mode": mode, "scope": scope, "file_results": candidates["files"], "line_results": candidates["lines"]}
    profile = reranker_profile
    assert profile is not None
    reranker = QwenRerankerRuntime(
        resolve_reranker_model_path(devroot, str(profile["generator_revision"]), reranker_path)
    )
    try:
        if reranker.query_token_count(query) > int(profile["query_token_limit"]):
            raise KaizenDenied(
                "DENIED_Q12_QUERY_TOKEN_LIMIT",
                {"limit": profile["query_token_limit"], "required_action": "shorten the query"},
                exit_code=2,
            )
        hydrated = _hydrate_candidates(devroot, candidates["lines"])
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
            int(row["line_number"]),
            int(row["line_id"]),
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
        "line_results": ranked[:limit],
    }
