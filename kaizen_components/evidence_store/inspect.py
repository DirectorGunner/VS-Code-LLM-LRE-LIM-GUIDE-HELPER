"""Bounded top-level function fragments for kaizen_components.evidence."""

from __future__ import annotations

from ..evidence_support import (
    KaizenDenied,
    fetch_all,
    fetch_one,
)


def inspect_evidence(args: Any) -> dict[str, Any]:
    """E5 entry: dump one document/block/chunk row plus per-model embedding coverage and the active model."""
    record_id = getattr(args, "id", None)
    if not record_id:
        raise KaizenDenied("DENIED_ID_REQUIRED", {"required_action": "resubmit with --id"}, exit_code=2)
    kind = getattr(args, "kind", None) or "document"
    tables = {"document": "evidence_documents", "block": "evidence_blocks", "chunk": "evidence_chunks"}
    table = tables.get(kind)
    if table is None:
        raise KaizenDenied(
            "DENIED_KIND_INVALID",
            {"kind": kind, "required_action": "use --kind document|block|chunk"},
            exit_code=2,
        )
    queries = {
        "document": "SELECT * FROM evidence_documents WHERE id = ? AND is_test = 0",
        "block": (
            "SELECT b.* FROM evidence_blocks b JOIN evidence_documents d ON d.id = b.document_id "
            "WHERE b.id = ? AND d.is_test = 0"
        ),
        "chunk": (
            "SELECT c.* FROM evidence_chunks c JOIN evidence_documents d ON d.id = c.document_id "
            "WHERE c.id = ? AND d.is_test = 0"
        ),
    }
    row = fetch_one(queries[kind], (record_id,))
    if row is None:
        raise KaizenDenied("DENIED_RECORD_NOT_FOUND", {"id": record_id, "table": table}, exit_code=1)
    columns = [r[1] for r in fetch_all(f"PRAGMA table_info({table})")]
    record = dict(zip(columns, row))
    result: dict[str, Any] = {"status": "OK", "record": record}
    # Additive (SCHEMA_VERSION stays 1): embeddings live per-(chunk, model) in chunk_embeddings. Surface which models index
    # this chunk/document and which is active, so an operator can see coverage before B7 --activate.
    from ..db import get_active_embedding_model

    active = get_active_embedding_model()
    from kaizen_components import vector_store

    if kind == "chunk":
        idx = vector_store.evidence_chunks("evidence", [record_id])
        result["embeddings"] = sorted(
            ({"model": row["embedding_model"], "dim": row["dim"],
              "active": row["embedding_model"] == active} for row in idx),
            key=lambda entry: entry["model"],
        )
    elif kind == "document":
        chunk_ids = [r[0] for r in fetch_all(
            "SELECT c.id FROM evidence_chunks c "
            "JOIN evidence_documents d ON d.id = c.document_id "
            "WHERE c.document_id = ? AND d.is_test = 0",
            (record_id,),
        )]
        coverage: dict[str, dict[str, Any]] = {}
        if chunk_ids:
            # The id set is the argument now, not an interpolated ``IN`` clause: the placeholder run
            # is emitted inside the funnel from the validated set's LENGTH, and a set larger than one
            # request is batched by the client rather than encoded into a frame the transport would
            # refuse. A document with more chunks than the old 5,000-row cap used to lose coverage
            # silently here.
            rows = vector_store.evidence_chunks("evidence", chunk_ids)
            for row in rows:
                model, dim = row["embedding_model"], row["dim"]
                entry = coverage.setdefault(model, {"model": model, "chunks_indexed": 0, "dim": dim})
                entry["chunks_indexed"] += 1
                entry["dim"] = max(entry["dim"], dim)
        result["embeddings"] = [
            {**entry, "active": entry["model"] == active}
            for entry in sorted(coverage.values(), key=lambda e: e["model"])
        ]
    return result
