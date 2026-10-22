"""Cluster near-duplicate GOTCHA/LEARNED/LEARNING records by cosine over
embeddings, for HUMAN triage. It NEVER merges or mutates records, it writes a markdown report + a
``reports`` row (reusing the improvement-lab report-write pattern) that a human reviews.
"""

from __future__ import annotations

import json
import math
from typing import Any

from kaizen_components.language_text import word
from .backends import embed_batched, get_embedding_backend
from .db import fetch_all, new_id, now, write_tx
from .denials import KaizenDenied
from .hashing import file_sha256, utc_text_hash
from .paths import REPORT_ROOT, stored_path

_LIFECYCLE_KINDS = {
    "gotcha": "SELECT id, title, summary FROM gotcha "
              "WHERE status = 'active' ORDER BY created_at DESC LIMIT ?",
    "learned": "SELECT id, title, summary FROM learned "
               "ORDER BY created_at DESC LIMIT ?",
    "learning": "SELECT id, title, summary FROM learning "
                "ORDER BY created_at DESC LIMIT ?",
}


def _cosine(a: list[float], b: list[float]) -> float:
    """Cosine similarity of equal-length vectors; returns 0.0 when either norm is zero."""
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


def _single_link_clusters(vectors: list[list[float]], threshold: float) -> list[list[int]]:
    """Union-find single-link clustering on cosine >= threshold. Returns lists of member indices."""
    n = len(vectors)
    parent = list(range(n))
    norms = [math.sqrt(sum(value * value for value in vector)) for vector in vectors]

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for i in range(n):
        for j in range(i + 1, n):
            denominator = norms[i] * norms[j]
            similarity = (
                sum(x * y for x, y in zip(vectors[i], vectors[j])) / denominator
                if denominator else 0.0
            )
            if similarity >= threshold:
                ri, rj = find(i), find(j)
                if ri != rj:
                    parent[ri] = rj
    groups: dict[int, list[int]] = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(i)
    return [sorted(members) for members in groups.values()]


def cluster_records(args: Any) -> dict[str, Any]:
    """Cluster records for human triage without mutating them."""
    kind = (getattr(args, "kind", None) or "gotcha").strip().lower()
    if kind not in _LIFECYCLE_KINDS:
        raise KaizenDenied(
            "DENIED_DEDUP_KIND",
            {"kinds": [*_LIFECYCLE_KINDS], "required_action": word('runtime.core.required_action.pass_kind_gotcha_learned')},
            exit_code=2,
        )
    raw_limit = getattr(args, "limit", None)
    raw_threshold = getattr(args, "threshold", None)
    limit = int(200 if raw_limit is None else raw_limit)
    threshold = float(0.85 if raw_threshold is None else raw_threshold)  # cosine SIMILARITY threshold
    if not 0.0 <= threshold <= 1.0:
        raise KaizenDenied(
            "DENIED_DEDUP_THRESHOLD",
            {"threshold": threshold, "required_action": word('runtime.core.required_action.pass_threshold_between')},
            exit_code=2,
        )

    backend = get_embedding_backend()
    vectors: list[list[float]] | None = None
    vector_source = "embedded"
    dropped_dimension_mismatch = 0

    if backend is None:
        raise KaizenDenied(
            "DENIED_BACKEND_UNCONFIGURED",
            {"required_action": word('runtime.core.required_action.set_embed_model_backend')},
            exit_code=2,
        )
    rows = fetch_all(_LIFECYCLE_KINDS[kind], (limit,))
    ids = [r[0] for r in rows]
    texts = [f"{r[1]} {r[2]}".strip() for r in rows]

    if len(ids) < 2:
        return {
            "status": "OK",
            "kind": kind,
            "records": len(ids),
            "clusters": 0,
            "source": vector_source,
            "dropped_dimension_mismatch": dropped_dimension_mismatch,
            "note": word('runtime.core.answer.fewer_comparable_records_nothing'),
        }

    if vectors is None:
        vectors = embed_batched(
            backend, texts,
        )  # raises DENIED if the backend is unreachable
    clusters = [c for c in _single_link_clusters(vectors, threshold) if len(c) > 1]

    out_dir = REPORT_ROOT
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"dedup-{kind}.md"
    lines = [
        f"# Near-duplicate {kind} records",
        "",
        f"Records: {len(ids)}  |  Near-duplicate clusters: {len(clusters)}  |  cosine >= {threshold}  |  vectors: {vector_source}",
        "",
        "Human triage only, duplicate detection never merges or mutates records.",
        "",
    ]
    for cluster in clusters:
        lines.append(f"## Cluster of {len(cluster)}")
        for i in cluster:
            lines.append(f"- `{ids[i]}` {texts[i][:120]}")
        lines.append("")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")

    record_id = new_id("rp")
    created = now()
    summary = f"Near-duplicate {kind}: {len(clusters)} cluster(s) over {len(ids)} records (human triage)."
    content_hash = utc_text_hash({"id": record_id, "kind": kind, "clusters": len(clusters), "records": len(ids)})

    def op(conn: Any, _attempt: int) -> None:
        conn.execute(
            "INSERT INTO reports (id, created_at, report_type, scope, path, summary, content_hash) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (record_id, created, "dedup", kind, stored_path(path), summary, content_hash),
        )

    write_tx(op)
    return {
        "status": "OK",
        "kind": kind,
        "records": len(ids),
        "clusters": len(clusters),
        "source": vector_source,
        "dropped_dimension_mismatch": dropped_dimension_mismatch,
        "path": stored_path(path),
        "sha256": file_sha256(path),
        "top_clusters": [[ids[i] for i in c] for c in clusters[:5]],
        "note": word('runtime.core.answer.human_triage_duplicate_detection'),
    }
