"""Stdlib OpenAI-compatible HTTP client with embeddings and chat support."""

from __future__ import annotations

from .openai_compatibility.chat import OpenAICompatChat
from .openai_compatibility.embeddings import OpenAICompatEmbeddings
from .openai_compat_support import (
    STREAM_FRAME_CHECKPOINT,
    STREAM_POLL_INTERVAL_SECONDS,
    WireObserver,
)


class OpenAICompatClient(OpenAICompatEmbeddings, OpenAICompatChat):
    """OpenAI-compatible client using only the standard-library HTTP stack."""


__all__ = [
    "OpenAICompatClient",
    "STREAM_FRAME_CHECKPOINT",
    "STREAM_POLL_INTERVAL_SECONDS",
    "WireObserver",
]
