"""Model-free size reporting for code-vector model snapshots under the declared model roots."""

from __future__ import annotations

import os
from pathlib import Path

from .model_runtime import model_id, model_root
from ..db import read_retry
from ..denials import KaizenDenied


def _snapshot_report(
    *,
    lane: str,
    revision: str,
    explicit: str | None = None,
) -> dict[str, object]:
    model = model_id(lane)
    try:
        managed = model_root(lane).resolve(strict=False)
    except KaizenDenied:
        # No declared root holds the model directory, which for a size report is the same answer
        # as an absent snapshot: nothing is installed to measure.
        return {"model": model, "revision": revision, "state": "missing_or_invalid", "installed_bytes": 0}
    candidate = Path(explicit).expanduser() if explicit else managed / "snapshots" / revision
    try:
        resolved = candidate.resolve(strict=True)
        resolved.relative_to(managed)
        if not resolved.is_dir() or resolved.name != revision:
            raise ValueError
    except (OSError, ValueError):
        return {"model": model, "revision": revision, "state": "missing_or_invalid", "installed_bytes": 0}
    total = 0
    for current, directories, filenames in os.walk(resolved, topdown=True, followlinks=False):
        root = Path(current)
        directories[:] = [
            name for name in directories
            if not (root / name).is_symlink()
            and not bool(getattr(root / name, "is_junction", lambda: False)())
        ]
        for filename in filenames:
            artifact = root / filename
            try:
                target = artifact.resolve(strict=True)
                target.relative_to(managed)
                total += target.stat().st_size
            except (OSError, ValueError):
                return {"model": model, "revision": revision, "state": "invalid", "installed_bytes": 0}
    return {"model": model, "revision": revision, "state": "installed", "installed_bytes": total}


def installed_model_artifacts(
    embedding_revision: str,
    embedding_path: str | None,
) -> dict[str, dict[str, object]]:
    """Report logical snapshot bytes without loading either model."""

    reranker = read_retry(lambda conn: conn.execute(
        "SELECT generator_revision FROM code_vector_reranker_profiles WHERE state='active'"
    ).fetchone())
    result = {
        "embedding": _snapshot_report(
            lane="embedding",
            revision=embedding_revision,
            explicit=embedding_path,
        ),
    }
    if reranker:
        result["reranker"] = _snapshot_report(
            lane="reranker",
            revision=str(reranker[0]),
        )
    else:
        result["reranker"] = {
            "model": model_id("reranker"),
            "state": "not_active",
            "installed_bytes": 0,
        }
    return result
