"""Atomically retain each provider invocation beneath its campaign without touching provider homes."""

from __future__ import annotations

import base64
from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import stat
from uuid import uuid4

from kaizen_components.paths import shown_error
from kaizen_components.language_text import word
from kaizen_components.reprose_engine import serialization
from kaizen_components.reprose_engine.monitor.controller_bounds import ControllerError
from kaizen_components.reprose_engine.monitor.controller_publication_guard import (
    GuardedPublication,
    held_directory_guard,
)


def _blob(raw: bytes) -> dict:
    if type(raw) is not bytes:
        raise TypeError("provider streams must be exact bytes")
    result = {"bytes": len(raw), "sha256": sha256(raw).hexdigest()}
    try:
        result.update(encoding="utf-8", text=raw.decode("utf-8", errors="strict"))
    except UnicodeDecodeError:
        result.update(encoding="base64", base64=base64.b64encode(raw).decode("ascii"))
    return result


def _answer_fields(answer, state, problem, observed, basis):
    if state not in {"not-applicable", "retained", "absent", "unreadable", "oversized"}:
        raise ValueError("provider answer state is not recognised")
    if (answer is None) == (state == "retained"):
        raise ValueError("retained answer state must match available bytes")
    if not isinstance(problem, str):
        raise TypeError("provider answer problem must be text")
    if observed is not None and (type(observed) is not int or observed < 0):
        raise TypeError("provider answer observed size must be a non-negative integer or null")
    if basis not in {"unavailable", "retained", "stat-snapshot", "read-lower-bound"}:
        raise ValueError("provider answer size basis is not recognised")
    encoded = None if answer is None else _blob(answer)
    if answer is not None:
        if observed not in (None, len(answer)) or basis not in {"unavailable", "retained"}:
            raise ValueError("retained provider answer size evidence is inconsistent")
        observed, basis = len(answer), "retained"
    elif basis == "retained":
        raise ValueError("retained answer size requires available bytes")
    if observed is None and basis != "unavailable":
        raise ValueError("provider answer size basis requires an observed size")
    if state == "oversized" and observed is None:
        raise ValueError("oversized provider answer requires an observed size")
    if basis == "read-lower-bound" and state != "oversized":
        raise ValueError("answer size lower bound requires an oversized answer")
    return {"answer": encoded, "answer_state": state, "answer_problem": problem,
            "answer_observed_bytes": observed, "answer_size_basis": basis}


def _native_ids(raw: bytes, provider: str) -> list[str]:
    try:
        parsed = json.loads(raw)
        rows = parsed if isinstance(parsed, list) else [parsed]
    except (ValueError, UnicodeError, RecursionError):
        rows = []
        for line in raw.splitlines():
            try:
                rows.append(json.loads(line))
            except (ValueError, UnicodeError, RecursionError):
                continue
    key = "session_id" if provider == "claude_code" else "thread_id"
    return sorted({row[key] for row in rows if isinstance(row, dict) and isinstance(row.get(key), str)
                   and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,255}", row[key])})


def _identity(guard):
    found = guard.revalidated_identity()
    # POSIX ctime changes when sibling calls publish; the inode remains the held directory.
    return found.platform, found.device, found.inode, found.generation if found.platform == "windows" else None


@contextmanager
def _child(guard, name, create):
    operation = guard.ensure_subdirectory(name) if create else guard.subdirectory(name, guard.entry_stat(name))
    with operation as child:
        yield child


class CampaignCall:
    """Publish before execution, checkpoint exact output, and record one terminal outcome."""

    def __init__(self, campaign_root: Path, provider: str, task_id: str, tag: str, prompt: str,
                 model: str | None, effort: str | None, system_prompt: str | None = None):
        if provider not in {"claude_code", "codex"}:
            raise ValueError("campaign provider must be claude_code or codex")
        root = Path(campaign_root)
        if not root.is_absolute() or ".." in root.parts:
            raise ValueError("campaign root must be an absolute path without parent traversal")
        if any(not isinstance(value, str) for value in (task_id, tag, prompt)):
            raise TypeError("task, tag, and prompt must be text")
        if any(value is not None and not isinstance(value, str) for value in (model, effort, system_prompt)):
            raise TypeError("model, effort, and system prompt must be text or null")
        self.call_id = uuid4().hex
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        self.path = root / "sessions" / provider / f"{stamp}-{self.call_id}.json"
        self._root, self._provider = root, provider
        self._active = False
        self._started = False
        self._identities = {}
        self._stored_bytes = 0
        self._stored_hash = ""
        self._record = {
            "schema_version": 1, "kind": "reprose-provider-call", "call_id": self.call_id,
            "campaign_root": str(root), "provider": provider, "task_id": task_id, "tag": tag,
            "model": model, "effort": effort, "prompt": prompt, "system_prompt": system_prompt,
            "state": "running", "started_at": None, "updated_at": None, "finished_at": None,
            "stdout": None, "stderr": None, "return_code": None, "native_session_ids": [],
            **_answer_fields(None, "not-applicable", "", None, "unavailable"),
        }

    def _check_directory(self, label, guard):
        found = _identity(guard)
        if self._identities and self._identities[label] != found:
            raise ControllerError("campaign archive directory identity changed")

    def _check_file(self, guard, initial):
        try:
            found = guard.entry_stat(self.path.name)
        except FileNotFoundError:
            if initial:
                return
            raise ControllerError("campaign archive disappeared") from None
        if initial:
            raise FileExistsError("campaign call archive already exists")
        if not stat.S_ISREG(found.st_mode) or getattr(found, "st_file_attributes", 0) & 0x400:
            raise ControllerError("campaign archive is not a regular file")
        with guard.binary_reader(self.path.name, found, label=word('runtime.reprose_engine.answer.campaign_archive')) as handle:
            previous = handle.read(self._stored_bytes + 1)
        if len(previous) != self._stored_bytes or sha256(previous).hexdigest() != self._stored_hash:
            raise ControllerError("campaign archive bytes changed outside this invocation")

    def _publish(self, record, *, initial=False):
        candidate = {**record, "updated_at": serialization.utc_now()}
        raw = serialization.canonical_bytes(candidate, indent=2)
        held = json.loads(raw)
        if held != candidate:
            raise ValueError("campaign archive values must round-trip exactly through JSON")
        with held_directory_guard(self._root, ()) as root:
            self._check_directory("root", root)
            with _child(root, "sessions", initial) as sessions:
                self._check_directory("sessions", sessions)
                with _child(sessions, self._provider, initial) as provider:
                    self._check_directory("provider", provider)
                    self._check_file(provider, initial)
                    publisher = GuardedPublication(
                        provider.path, provider.identities, runs_fd=provider._directory_fd,
                        windows_handle=provider._windows_handle,
                    )
                    publisher.publish(self.path, raw, serialization.atomic_bytes)
                    identities = {"root": _identity(root), "sessions": _identity(sessions),
                                  "provider": _identity(provider)}
        self._identities = identities
        self._record = held
        self._stored_bytes, self._stored_hash = len(raw), sha256(raw).hexdigest()

    def __enter__(self):
        if self._started:
            raise RuntimeError("campaign call context cannot be reused")
        self._started = True
        self._publish({**self._record, "started_at": serialization.utc_now()}, initial=True)
        self._active = True
        return self

    def _running(self):
        if not self._active or self._record["state"] != "running":
            raise RuntimeError("campaign call is not running")

    def capture(self, stdout: bytes, stderr: bytes, return_code: int | None, *,
                answer: bytes | None = None, answer_state: str = "not-applicable", answer_problem: str = "",
                answer_observed_bytes: int | None = None, answer_size_basis: str = "unavailable"):
        self._running()
        if return_code is not None and type(return_code) is not int:
            raise TypeError("provider return code must be an integer or null")
        streams = {"stdout": _blob(stdout), "stderr": _blob(stderr), "return_code": return_code}
        answer_fields = _answer_fields(answer, answer_state, answer_problem, answer_observed_bytes, answer_size_basis)
        if self._record["stdout"] is not None:
            if any(self._record[key] != value for key, value in streams.items()):
                raise ValueError("a capture cannot replace previously retained provider streams")
            if self._record["answer_state"] != "not-applicable" and any(
                    self._record[key] != value for key, value in answer_fields.items()):
                raise ValueError("a capture cannot replace previously retained answer evidence")
        self._publish({**self._record, **streams, **answer_fields,
                       "native_session_ids": _native_ids(stdout, self._provider)})

    def finish(self, patches: list, usage: dict):
        self._running()
        if type(patches) is not list or type(usage) is not dict:
            raise TypeError("campaign patches must be a list and usage must be an object")
        if self._record["stdout"] is None:
            raise RuntimeError("campaign call must capture output before finish")
        self._publish({**self._record, "state": "answered", "patches": patches, "usage": usage,
                       "finished_at": serialization.utc_now()})

    def _failed(self, error):
        self._publish({**self._record, "state": "failed", "finished_at": serialization.utc_now(),
                       "error": {"type": type(error).__name__, "message": str(error)}})

    def __exit__(self, error_type, error, traceback):
        try:
            if error is not None:
                if self._record["stdout"] is None and type(getattr(error, "provider_stdout", None)) is bytes \
                        and type(getattr(error, "provider_stderr", None)) is bytes:
                    try:
                        self.capture(error.provider_stdout, error.provider_stderr,
                                     getattr(error, "provider_return_code", None))
                    except BaseException as retention:
                        error.add_note(f"campaign stream capture failed: {type(retention).__name__}: {shown_error(retention)}")
                try:
                    self._failed(error)
                except BaseException as retention:
                    error.add_note(f"campaign archive update failed: {type(retention).__name__}: {shown_error(retention)}")
                return False
            if self._record["state"] != "answered":
                unfinished = RuntimeError("campaign call exited without finish")
                self._failed(unfinished)
                raise unfinished
            return False
        finally:
            self._active = False


__all__ = ("CampaignCall",)
