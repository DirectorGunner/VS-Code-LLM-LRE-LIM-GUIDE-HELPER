"""Shared transport declarations for the stdlib OpenAI-compatible client."""

from __future__ import annotations

import json
import socket
import time
import urllib.error
import urllib.request
from typing import Any, Callable, Iterator

from ..denials import KaizenDenied
from .http_retry import http_open


WireObserver = Callable[[str, bytes], None]
STREAM_FRAME_CHECKPOINT = "_kaizen_stream_frame_checkpoint_v1"
STREAM_POLL_INTERVAL_SECONDS = 0.5


class _CallbackFailure(Exception):
    """Carry an observer or delta callback failure through transport normalization."""

    def __init__(self, cause: Exception) -> None:
        super().__init__(type(cause).__name__)
        self.cause = cause
