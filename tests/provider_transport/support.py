from __future__ import annotations

import io
import json
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest import mock

from kaizen_components.orchestration.adapters import claude_cli
from kaizen_components.orchestration.adapters import codex
from kaizen_components.orchestration import children

class _RetainedInput:
    def __init__(self) -> None:
        self.value = ""
        self.closed = False

    def write(self, value: str) -> int:
        self.value += value
        return len(value)

    def flush(self) -> None:
        return None

    def close(self) -> None:
        self.closed = True

class _EmptyError:
    def __init__(self) -> None:
        self.closed = False

    def close(self) -> None:
        self.closed = True

    def readline(self, size: int = -1) -> str:
        del size
        return ""

class _StaticError(_EmptyError):
    def __init__(self, lines: list[str]) -> None:
        super().__init__()
        self._lines = list(lines)

    def readline(self, size: int = -1) -> str:
        if not self._lines:
            return ""
        line = self._lines.pop(0)
        return line if size < 0 else line[:size]

class _ReadFailure(_EmptyError):
    def readline(self, size: int = -1) -> str:
        del size
        raise OSError("fixture stderr read failure")

class _StaticOutput:
    def __init__(self, lines: list[str], returncode: int = 0) -> None:
        self._lines = list(lines)
        self._returncode = returncode
        self.process: _FakeProcess | None = None
        self.closed = False

    def readline(self, size: int = -1) -> str:
        if self._lines:
            line = self._lines.pop(0)
            return line if size < 0 else line[:size]
        assert self.process is not None
        self.process.returncode = self._returncode
        return ""

    def close(self) -> None:
        self.closed = True

class _BinaryOutput:
    def __init__(self, value: bytes) -> None:
        self.buffer = io.BytesIO(value)
        self.closed = False

    def close(self) -> None:
        self.closed = True
        self.buffer.close()

class _BlockingOutput:
    def __init__(self, first: str) -> None:
        self._first = first
        self._sent = False
        self._release = threading.Event()
        self.process: _FakeProcess | None = None
        self.closed = False

    def readline(self, size: int = -1) -> str:
        del size
        if not self._sent:
            self._sent = True
            return self._first
        self._release.wait(5)
        return ""

    def release(self) -> None:
        self._release.set()

    def close(self) -> None:
        self.closed = True
        self._release.set()

class _FakeProcess:
    def __init__(
        self,
        output: _StaticOutput | _BlockingOutput | _BinaryOutput,
        stderr_lines: list[str] | None = None,
    ) -> None:
        self.stdin = _RetainedInput()
        self.stdout = output
        self.stderr = _StaticError(stderr_lines or [])
        self.returncode: int | None = None
        if hasattr(output, "process"):
            output.process = self

    def poll(self) -> int | None:
        return self.returncode

    def wait(self, timeout: float | None = None) -> int:
        del timeout
        if self.returncode is None:
            self.returncode = 0
        return self.returncode

class _FakeChild:
    _next_pid = 9200

    def __init__(
        self,
        output: _StaticOutput | _BlockingOutput | _BinaryOutput,
        stderr_lines: list[str] | None = None,
    ) -> None:
        self.process = _FakeProcess(output, stderr_lines)
        self.pid = self._next_pid
        type(self)._next_pid += 1
        self.killed = False

    def poll(self) -> int | None:
        return self.process.poll()

    def kill_tree(self) -> None:
        self.killed = True
        self.process.returncode = -9
        release = getattr(self.process.stdout, "release", None)
        if callable(release):
            release()

class _Spawner:
    def __init__(
        self,
        outputs: list[_StaticOutput | _BlockingOutput | _BinaryOutput],
        stderr_batches: list[list[str]] | None = None,
    ) -> None:
        self.outputs = list(outputs)
        self.stderr_batches = list(stderr_batches or [])
        self.calls: list[dict[str, Any]] = []
        self.children: list[_FakeChild] = []

    def __call__(self, cmd: list[str], **kwargs: Any) -> _FakeChild:
        self.calls.append({"cmd": list(cmd), **kwargs})
        stderr_lines = self.stderr_batches.pop(0) if self.stderr_batches else []
        child = _FakeChild(self.outputs.pop(0), stderr_lines)
        self.children.append(child)
        return child

def _line(value: dict[str, Any]) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "\n"

__all__ = tuple(name for name in globals() if not name.startswith('__'))
