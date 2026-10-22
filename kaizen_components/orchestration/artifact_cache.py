"""Immutable artifacts beneath the project data root's runtime folder, with bounded retention metadata."""

from __future__ import annotations

from .artifact_cache_store.lifecycle_and_cleanup import ArtifactCacheLifecycleAndCleanup
from .artifact_cache_store.store_and_read import ArtifactCacheStoreAndRead
from .artifact_cache_support import (
    ARTIFACT_KINDS,
    ARTIFACT_ORIGINS,
    CONTEXT_ARTIFACT_ORIGINS,
    ArtifactCacheError,
    CachedArtifact,
)


class ArtifactCache(ArtifactCacheStoreAndRead, ArtifactCacheLifecycleAndCleanup):
    """Content-addressed cache shared by attachments, governed context, and approval diffs."""


__all__ = [
    "ARTIFACT_KINDS",
    "ARTIFACT_ORIGINS",
    "CONTEXT_ARTIFACT_ORIGINS",
    "ArtifactCache",
    "ArtifactCacheError",
    "CachedArtifact",
]
