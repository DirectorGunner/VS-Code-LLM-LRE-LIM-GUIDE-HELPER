"""Model-free size reporting for DEVROOT-managed Q12 model snapshots."""

from __future__ import annotations

import os
from pathlib import Path

from .profiles import DEFAULT_EMBEDDING_MODEL, DEFAULT_RERANKER_MODEL
from ..db import read_retry


def _snapshot_report(
    *,
    devroot: Path,
    model: str,
    revision: str,
    default_directory: str,
    explicit: str | None = None,
) -> dict[str, object]:
    managed = (devroot / "models").resolve(strict=False)
    candidate = Path(explicit).expanduser() if explicit else managed / "hub" / default_directory / "snapshots" / revision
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
    devroot: Path,
    embedding_revision: str,
    embedding_path: str | None,
) -> dict[str, dict[str, object]]:
    """Report logical snapshot bytes without loading either model."""

    reranker = read_retry(lambda conn: conn.execute(
        "SELECT generator_revision FROM code_vector_reranker_profiles WHERE state='active'"
    ).fetchone())
    result = {
        "embedding": _snapshot_report(
            devroot=devroot,
            model=DEFAULT_EMBEDDING_MODEL,
            revision=embedding_revision,
            default_directory="models--Qwen--Qwen3-Embedding-8B",
            explicit=embedding_path,
        ),
    }
    if reranker:
        result["reranker"] = _snapshot_report(
            devroot=devroot,
            model=DEFAULT_RERANKER_MODEL,
            revision=str(reranker[0]),
            default_directory="models--Qwen--Qwen3-Reranker-8B",
        )
    else:
        result["reranker"] = {
            "model": DEFAULT_RERANKER_MODEL,
            "state": "not_active",
            "installed_bytes": 0,
        }
    return result
