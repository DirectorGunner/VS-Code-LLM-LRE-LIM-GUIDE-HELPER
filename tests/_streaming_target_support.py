"""Focused D1/D2 streaming transport, normalization, ring, and fail-closed proof."""

from __future__ import annotations

import io
import json
import os
import threading
import time
import urllib.error
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

from kaizen_components.backends.openai_compat import STREAM_FRAME_CHECKPOINT, OpenAICompatClient
from kaizen_components.denials import KaizenDenied
from kaizen_components.orchestration import policy
from kaizen_components.orchestration.adapters.claude_sdk import ClaudeSdkAdapter
from kaizen_components.orchestration.claude_worker_protocol import WorkerProtocolError
from kaizen_components.orchestration.adapters.local_llm import LocalLLMAdapter, _FinalDeltaExtractor
from kaizen_components.orchestration.session_drive import (
    DELTA_BATCH_MAX_BYTES,
    DELTA_RING_MAX_BYTES,
    DELTA_RING_MAX_CHUNKS,
    DeltaRing,
    DrivenSession,
)
from kaizen_components.orchestration.supervisor import Supervisor, _GENERATION_PROGRESS_MAX

class _Lines:
    """Minimal context-managed urlopen response stub that returns queued byte lines; supplied data may intentionally exceed the requested readline limit for denial tests."""
    def __init__(self, lines: list[bytes]) -> None:
        self.lines = list(lines)

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def readline(self, _limit: int) -> bytes:
        return self.lines.pop(0) if self.lines else b""

class _Body:
    """Minimal context-managed buffered response for non-stream transport tests."""

    def __init__(self, body: bytes) -> None:
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self, limit: int = -1) -> bytes:
        return self.body if limit < 0 else self.body[:limit]

class _ScriptedSSEServer:
    """An in-process real-socket SSE endpoint: ``script(handler)`` writes the streamed body.

    A REAL socket (not a mocked urlopen) is required to exercise the F5 silent-transport
    cancellation cadence, which shortens the response socket's timeout for bounded polling.
    """

    def __init__(self, script) -> None:
        outer = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.0"

            def do_POST(self):  # noqa: N802 -- BaseHTTPRequestHandler naming
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                try:
                    outer.script(self)
                except (ConnectionError, OSError):
                    pass  # the client canceled and closed the socket mid-write

            def log_message(self, *_args):
                pass

        self.script = script
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.base_url = f"http://127.0.0.1:{self.server.server_address[1]}/v1"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()

def _sse_headers(handler) -> None:
    handler.send_response(200)
    handler.send_header("Content-Type", "text/event-stream")
    handler.end_headers()
    handler.wfile.flush()

class _CadenceStop(Exception):
    """The checkpoint's cancellation signal for these tests."""

__all__ = tuple(name for name in globals() if not name.startswith('__'))
