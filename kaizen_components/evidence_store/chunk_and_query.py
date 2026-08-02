"""Bounded top-level function fragments for kaizen_components.evidence."""

from __future__ import annotations

from ..evidence_support import (
    KAIZEN_ENUMS,
    KaizenDenied,
    _CHUNK_COLS,
    _RRF_K0,
    _public_value,
    fetch_all,
    fetch_one,
    like_pattern,
    new_id,
    now,
    os,
    utc_text_hash,
    validate_record,
    write_tx,
)
from .ingest import (
    _estimate_tokens,
    _heading_before,
    _recursive_chunk,
    _semantic_chunk,
    _split_segments,
)
from ..legacy_test_rows import product_row_flag
def chunk_document(args: Any) -> dict[str, Any]:
    """E3 entry: rebuild full_text from ordered blocks, chunk recursive/semantic, schema-gate each chunk, optional embed with graceful degrade; NOT idempotent (re-run duplicates, F1)."""
    is_test = product_row_flag(args)
    effective_fetch_one = _public_value("fetch_one", fetch_one)
    effective_fetch_all = _public_value("fetch_all", fetch_all)
    effective_write_tx = _public_value("write_tx", write_tx)
    document_id = getattr(args, "id", None)
    if not document_id:
        raise KaizenDenied("DENIED_ID_REQUIRED", {"required_action": "resubmit with --id (document id)"}, exit_code=2)
    doc = effective_fetch_one(
        "SELECT id, source_lock_id FROM evidence_documents WHERE id = ? AND is_test = 0",
        (document_id,),
    )
    if doc is None:
        raise KaizenDenied("DENIED_RECORD_NOT_FOUND", {"id": document_id, "table": "evidence_documents"}, exit_code=1)
    source_lock_id = doc[1]
    block_rows = effective_fetch_all(
        "SELECT text FROM evidence_blocks WHERE document_id = ? "
        "AND EXISTS (SELECT 1 FROM evidence_documents d "
        "WHERE d.id = evidence_blocks.document_id AND d.is_test = 0) "
        "ORDER BY block_index",
        (document_id,),
    )
    if not block_rows:
        raise KaizenDenied("DENIED_NO_BLOCKS", {"id": document_id, "required_action": "ingest the document first"}, exit_code=1)
    full_text = "\n\n".join(r[0] for r in block_rows)

    chunker = getattr(args, "chunker", None) or "recursive"
    # `recursive` (default, deterministic) and `semantic` (embedder-backed) are implemented; the
    # remaining enum values (e.g. `neural`) are reserved. Rejecting unimplemented strategies up front
    # keeps the stored `chunker` label honest about the algorithm that actually ran.
    implemented = ("recursive", "semantic")
    if chunker not in implemented:
        raise KaizenDenied(
            "DENIED_CHUNKER_UNSUPPORTED",
            {
                "chunker": chunker,
                "implemented": list(implemented),
                "reserved": [c for c in KAIZEN_ENUMS["chunker"] if c not in implemented],
                "required_action": "use --chunker recursive (default) or semantic (needs an embedding backend)",
            },
            exit_code=2,
        )
    effective_chunker = chunker
    if chunker == "semantic":
        from ..backends import embed_batched, get_embedding_backend

        sem_backend = get_embedding_backend()
        if sem_backend is None:
            raise KaizenDenied(
                "DENIED_BACKEND_UNCONFIGURED",
                {"required_action": "semantic chunking needs an embedding backend: set KAIZEN_EMBED_MODEL (Ollama) or KAIZEN_EMBED_BACKEND=sentence-transformers"},
                exit_code=2,
            )
        segments = _split_segments(full_text)
        if len(segments) > 1:
            seg_vectors = embed_batched(
                sem_backend,
                [seg for seg, _start in segments],
                record_trace=True,
                task_id=getattr(args, "task_id", None),
                is_test=is_test,
            )
            pieces = _semantic_chunk(segments, seg_vectors)
        else:
            pieces = _recursive_chunk(full_text)
            effective_chunker = "recursive"
    else:
        pieces = _recursive_chunk(full_text)
    created = now()
    chunk_ids = [new_id("ec") for _ in pieces]

    # Build and schema-gate every chunk payload before writing, so the registered
    # evidence_chunk contract (chunker enum, context length) actually guards the write.
    records: list[tuple[str, dict[str, Any]]] = []
    for index, ((body, start, end), chunk_id) in enumerate(zip(pieces, chunk_ids)):
        payload = {
            "document_id": document_id,
            "source_lock_id": source_lock_id,
            "chunk_index": index,
            "text": body,
            "start_index": start,
            "end_index": end,
            "token_count": _estimate_tokens(body),
            # cap derived heading context to the schema bound so a long heading never aborts ingest
            "context": " ".join(_heading_before(full_text, start).split()[:60]),
            "chunker": effective_chunker,
            "backend": "native",
            "neighbor_prev_id": chunk_ids[index - 1] if index > 0 else None,
            "neighbor_next_id": chunk_ids[index + 1] if index < len(chunk_ids) - 1 else None,
        }
        validate_record("evidence_chunk", {k: v for k, v in payload.items() if v is not None})
        records.append((chunk_id, payload))

    # Optional embedding payoff: if an embedding backend is configured (opt-in via
    # KAIZEN_EMBED_MODEL), embed each chunk so E4 --semantic can rank by cosine. Absent or
    # unreachable -> store chunks without embeddings (the deterministic, lexical baseline).
    embeddings: list[list[float]] | None = None
    embedding_model: str | None = None
    embedding_note: str | None = None
    from ..backends import embed_batched, get_embedding_backend

    _embed_backend = get_embedding_backend()
    if _embed_backend is not None:
        try:
            # Batched: one unbatched call over a large corpus risks request-size and
            # memory failures. A wrong per-batch count is a data-integrity fault and
            # denies (same contract as B3 reembed) instead of silently storing
            # unembedded chunks.
            embeddings = embed_batched(
                _embed_backend, [payload["text"] for _cid, payload in records], record_trace=True,
                task_id=getattr(args, "task_id", None), is_test=is_test,
            )
            embedding_model = _embed_backend.model
        except KaizenDenied as denied:
            if denied.code == "DENIED_EMBED_MISMATCH":
                raise
            # Configured but unreachable -> graceful: store chunks without embeddings,
            # but say so in the payload instead of degrading silently.
            embeddings = None
            embedding_note = f"embedding backend unreachable ({denied.code}); chunks stored without embeddings, run B3 later"

    # Old embedding rows live in the evidence corpus shard; capture the outgoing chunk ids before the
    # control-DB re-chunk deletes them so the funnel can drop exactly those index rows afterwards.
    outgoing_chunk_ids = [r[0] for r in effective_fetch_all(
        "SELECT id FROM evidence_chunks WHERE document_id = ? "
        "AND EXISTS (SELECT 1 FROM evidence_documents d "
        "WHERE d.id = evidence_chunks.document_id AND d.is_test = 0)",
        (document_id,),
    )]

    def op(conn: Any, _attempt: int) -> None:
        # Re-chunk atomically replaces the document's chunk rows (embeddings are shard-side now).
        conn.execute(
            "DELETE FROM evidence_chunks WHERE document_id = ? "
            "AND EXISTS (SELECT 1 FROM evidence_documents d "
            "WHERE d.id = evidence_chunks.document_id AND d.is_test = 0)",
            (document_id,),
        )
        for chunk_id, payload in records:
            chunk_hash = utc_text_hash({"id": chunk_id, "text": payload["text"], "doc": document_id})
            conn.execute(
                "INSERT INTO evidence_chunks "
                "(id, created_at, document_id, source_lock_id, chunk_index, text, start_index, end_index, "
                "token_count, context, chunker, backend, neighbor_prev_id, neighbor_next_id, content_hash) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    chunk_id,
                    created,
                    document_id,
                    source_lock_id,
                    payload["chunk_index"],
                    payload["text"],
                    payload["start_index"],
                    payload["end_index"],
                    payload["token_count"],
                    payload["context"],
                    payload["chunker"],
                    payload["backend"],
                    payload["neighbor_prev_id"],
                    payload["neighbor_next_id"],
                    chunk_hash,
                ),
            )
        conn.execute(
            "UPDATE evidence_documents SET chunk_count = ? WHERE id = ? AND is_test = 0",
            (len(records), document_id),
        )

    effective_write_tx(op)
    # Embedding rows route through the evidence corpus funnel (ARC-054): drop the outgoing chunk ids'
    # index rows, then serialize the fresh per-(chunk, model) rows. Funnel trouble degrades gracefully
    # like an unreachable backend: chunks stay stored, B3 rebuilds the index later.
    from kaizen_components import vector_store
    from kaizen_components.code_vectors.shard_schema import encode_blob, pack_f32

    try:
        if outgoing_chunk_ids:
            vector_store.evidence_prune("evidence", chunk_ids=list(outgoing_chunk_ids))
        if embeddings is not None:
            vector_store.upsert("evidence", [
                {"chunk_id": chunk_id, "embedding_model": embedding_model, "dim": len(vector),
                 "embedding_b64": encode_blob(pack_f32(vector)), "created_at": created}
                for (chunk_id, _payload), vector in zip(records, embeddings)
            ], mode="replace")
    except KaizenDenied as denied:
        embeddings = None
        embedding_note = f"vector funnel unavailable ({denied.code}); chunks stored without embeddings, run B3 later"
    result = {
        "status": "OK",
        "document_id": document_id,
        "chunk_count": len(records),
        "chunker": chunker,
        "embedded": embeddings is not None,
        "embedding_model": embedding_model,
    }
    if embedding_note:
        result["embedding_note"] = embedding_note
    return result
def _chunk_record(row: tuple[Any, ...]) -> dict[str, Any]:
    """Map a chunk row (``_CHUNK_COLS`` + a trailing score) to a record; ``_text`` is internal."""
    text = row[6] or ""
    return {
        "id": row[0],
        "document_id": row[1],
        "source_lock_id": row[2],
        "context": row[3],
        "neighbor_prev_id": row[4],
        "neighbor_next_id": row[5],
        "snippet": text[:240],
        "score": row[7],
        "_text": text,
    }
def _vector_candidates(query: str, backend: Any, limit: int) -> tuple[list[dict[str, Any]], Any]:
    """Top-``limit`` candidates from the ACTIVE model's index (chunk_embeddings). Models coexist: other
    models' rows are simply not selected -- no "mismatch". Returns [] for an empty corpus; raises
    DENIED_EMBED_INDEX_ABSENT when chunks exist but the active model has no index yet."""
    from kaizen_components import vector_store

    from ..db import get_active_embedding_model

    active_model = get_active_embedding_model(default=backend.model)
    try:
        shard_models = {entry["embedding_model"]: entry["rows"] for entry in
                        (vector_store.status("evidence").get("models") or [])}
    except KaizenDenied as error:
        if error.code != "VECTOR_FUNNEL_UNAVAILABLE":
            raise
        from ..vector_registry import corpus_row, shard_file

        if shard_file(corpus_row("evidence")).is_file():
            raise
        # A missing shard proves that no embedding index exists without starting a funnel or
        # creating a database. The control-plane chunk count below decides empty versus absent.
        shard_models = {}
    if not shard_models.get(active_model):
        any_chunks = fetch_one(
            "SELECT COUNT(*) FROM evidence_chunks ec JOIN evidence_documents ed "
            "ON ed.id = ec.document_id WHERE ed.is_test = 0"
        )
        if any_chunks and any_chunks[0]:
            raise KaizenDenied(
                "DENIED_EMBED_INDEX_ABSENT",
                {
                    "active_model": active_model,
                    "required_action": f"the active embedding model has no index; build it with: python kaizen.py B3 --model {active_model} (or B7 --activate an indexed model)",
                },
                exit_code=2,
            )
        return [], backend  # empty corpus -> the lexical baseline handles the query
    # The query MUST be embedded by the active model (a query embedded by a different model than the
    # index returns meaningless "nearest" rows). Rebuild the backend for the active model if the
    # configured one differs -- the active model is authoritative, not the env.
    if backend.model != active_model:
        from ..backends import get_embedding_backend_for

        backend = get_embedding_backend_for(active_model)
    query_vectors = backend.embed([query], is_query=True)  # query prompt for instruction-tuned embedders; raises DENIED if unreachable
    if not query_vectors or not query_vectors[0]:
        raise KaizenDenied(
            "DENIED_EMBED_EMPTY",
            {"required_action": "embedding backend returned no vector for the query; check the model with B1"},
            exit_code=1,
        )
    # Rank inside the evidence funnel (ARC-054), then hydrate the ranked chunk ids from the
    # control-DB source of truth, preserving the funnel's distance order.
    from kaizen_components.code_vectors.shard_schema import pack_f32

    ranked = vector_store.search(
        "evidence", vector=pack_f32(query_vectors[0]), limit=limit, embedding_model=active_model,
    )
    if not ranked:
        return [], backend
    ordered_ids = [entry["chunk_id"] for entry in ranked]
    distance_by_id = {entry["chunk_id"]: entry["distance"] for entry in ranked}
    placeholders = ",".join("?" for _ in ordered_ids)
    rows = fetch_all(
        "SELECT ec.id, ec.document_id, ec.source_lock_id, ec.context, ec.neighbor_prev_id, "
        "ec.neighbor_next_id, ec.text FROM evidence_chunks ec JOIN evidence_documents ed "
        f"ON ed.id = ec.document_id WHERE ed.is_test = 0 AND ec.id IN ({placeholders})",
        tuple(ordered_ids),
    )
    by_id = {row[0]: row for row in rows}
    return [
        _chunk_record((*by_id[chunk_id][:7], distance_by_id[chunk_id]))
        for chunk_id in ordered_ids
        if chunk_id in by_id
    ], backend
def _lexical_candidates(query: str, limit: int) -> tuple[list[dict[str, Any]], str]:
    """Top-``limit`` escaped-LIKE lexical candidates (ARC-025 baseline) + the mode label."""
    pattern = like_pattern(query)
    rows = fetch_all(
        "SELECT ec.id, ec.document_id, ec.source_lock_id, ec.context, ec.neighbor_prev_id, "
        "ec.neighbor_next_id, ec.text, 0 FROM evidence_chunks ec JOIN evidence_documents ed "
        "ON ed.id = ec.document_id WHERE ed.is_test = 0 AND ec.text LIKE ? ESCAPE '\\' "
        "ORDER BY ec.created_at DESC LIMIT ?",
        (pattern, limit),
    )
    return [_chunk_record(r) for r in rows], "like"
def _rrf_fuse(ranked_lists: list[list[dict[str, Any]]]) -> list[dict[str, Any]]:
    """Reciprocal Rank Fusion over ranked record lists, keyed by chunk id. Deterministic."""
    fused: dict[str, dict[str, Any]] = {}
    for records in ranked_lists:
        for rank, rec in enumerate(records):
            entry = fused.setdefault(rec["id"], {"rec": rec, "rrf": 0.0})
            entry["rrf"] += 1.0 / (_RRF_K0 + rank + 1)
    ordered = sorted(fused.values(), key=lambda e: (-e["rrf"], e["rec"]["id"]))
    out: list[dict[str, Any]] = []
    for entry in ordered:
        rec = dict(entry["rec"])
        rec["score"] = round(entry["rrf"], 6)
        out.append(rec)
    return out
def query_evidence(args: Any) -> dict[str, Any]:
    """E4 entry: lexical(LIKE/FTS)/semantic/hybrid(RRF)/rerank retrieval; opt-in gating and mode labels; trace side effects; rerank orders only, never acceptance authority."""
    is_test = product_row_flag(args)
    query = getattr(args, "query", None)
    if not query:
        raise KaizenDenied("DENIED_QUERY_REQUIRED", {"required_action": "resubmit with --query"}, exit_code=2)
    limit = int(getattr(args, "limit", None) or 10)
    semantic = bool(getattr(args, "semantic", False))
    hybrid = bool(getattr(args, "hybrid", False))
    rerank = bool(getattr(args, "rerank", False))
    # A rerank/hybrid stage needs a deeper candidate pool than the final top-k; bounded by env.
    retrieve_n = max(limit, int(os.environ.get("KAIZEN_RETRIEVE_N", "50") or 50)) if (rerank or hybrid) else limit

    from ..backends import get_embedding_backend

    embed_backend = None
    active_embed_model: str | None = None
    vector_records: list[dict[str, Any]] = []
    if semantic or hybrid:
        embed_backend = get_embedding_backend()
        if embed_backend is None:
            # --semantic (alone) is OPT-IN and must not fall back silently; --hybrid degrades to lexical.
            if semantic and not hybrid:
                raise KaizenDenied(
                    "DENIED_BACKEND_UNCONFIGURED",
                    {"required_action": "set KAIZEN_EMBED_MODEL for --semantic search, or drop --semantic for lexical"},
                    exit_code=2,
                )
        else:
            import time as _t_mod

            from ..db import get_active_embedding_model

            # The active model (stored fact) is what E4 ranks against, not the configured env model.
            active_embed_model = get_active_embedding_model(default=embed_backend.model)
            _t0 = _t_mod.monotonic()
            vector_records, query_embed_backend = _vector_candidates(query, embed_backend, retrieve_n)
            # Record the query-embedding model call only when one actually happened. An empty corpus
            # returns [] WITHOUT embedding the query, so gating on vector_records avoids a phantom trace.
            if vector_records:
                from ..trace_records import record_model_call

                record_model_call(
                    lane="embedding", model=active_embed_model, provider=getattr(query_embed_backend, "name", None),
                    latency_ms=int((_t_mod.monotonic() - _t0) * 1000), count=1,
                    task_id=getattr(args, "task_id", None), is_test=is_test,
                )

    lexical_records: list[dict[str, Any]] = []
    lexical_mode = "like"
    # Lexical is needed for hybrid, for the default path, and as the --semantic fallback when nothing is embedded.
    if hybrid or not semantic or (semantic and not vector_records):
        lexical_records, lexical_mode = _lexical_candidates(query, retrieve_n)

    if hybrid:
        if embed_backend is not None and vector_records:
            records = _rrf_fuse([lexical_records, vector_records])
            mode = "hybrid"
        else:
            records = lexical_records
            mode = "hybrid(lexical-only)"
    elif semantic and vector_records:
        records = vector_records
        mode = "semantic"
    else:
        records = lexical_records
        mode = lexical_mode

    if rerank:
        from ..backends import get_rerank_backend

        rerank_backend = get_rerank_backend()
        if rerank_backend is None:
            raise KaizenDenied(
                "DENIED_BACKEND_UNCONFIGURED",
                {"required_action": "set KAIZEN_RERANK_BACKEND=sentence-transformers (and optionally KAIZEN_RERANK_MODEL) for --rerank, or drop --rerank"},
                exit_code=2,
            )
        for index, rec in enumerate(records):
            rec["_rank"] = index
        import time as _t_mod

        _t0 = _t_mod.monotonic()
        scores = rerank_backend.rank(query, [rec["_text"] for rec in records])
        if len(scores) != len(records):
            raise KaizenDenied(
                "DENIED_RERANK_MISMATCH",
                {"expected": len(records), "actual": len(scores), "required_action": "check the rerank backend"},
                exit_code=1,
            )
        from ..trace_records import record_model_call

        record_model_call(
            lane="rerank", model=rerank_backend.model, provider=getattr(rerank_backend, "name", None),
            latency_ms=int((_t_mod.monotonic() - _t0) * 1000), count=len(records),
            task_id=getattr(args, "task_id", None), is_test=is_test,
        )
        for rec, score in zip(records, scores):
            rec["rerank_score"] = float(score)
        # Stable sort: higher rerank score first, original rank as the deterministic tie-break.
        records.sort(key=lambda rec: (-rec.get("rerank_score", 0.0), rec.get("_rank", 0)))
        mode = f"{mode}+rerank"

    records = records[:limit]
    out = [{k: v for k, v in rec.items() if not k.startswith("_")} for rec in records]
    result: dict[str, Any] = {"status": "OK", "mode": mode, "query": query, "records": out}
    if vector_records:
        result["embedding_model"] = active_embed_model or embed_backend.model
    result["note"] = (
        "lexical=LIKE baseline; "
        "--semantic funnel-ranked corpus vectors, --hybrid RRF fusion, --rerank cross-encoder -- all opt-in. "
        "Reranking orders retrieved evidence; it is never an acceptance authority."
    )
    return result
