"""Internal lifecycle verification for the public :mod:`vector_store` seam.

The facade supplies its live transport, timeout, and ledger dependencies so callers may continue
to patch the established ``vector_store`` ownership seams without knowing about this module.
"""

from __future__ import annotations

import contextlib
import time
from contextvars import ContextVar
from typing import Any, Callable, Iterator

from .denials import KaizenDenied
from .paths import shown_error


Send = Callable[..., dict[str, Any]]
Shutdown = Callable[[str, str | None], dict[str, Any]]
RegistryCheck = Callable[[str], bool | None]
Retire = Callable[[str, list[str]], dict[str, Any]]


def funnel_is_live(corpus_id: str, *, send: Send) -> bool:
    """Return whether the published funnel answers and agrees with its identity."""
    from .vector_funnel import TOKEN_NAME, identity_agrees, read_identity
    from .vector_registry import funnel_runtime_dir

    runtime_dir = funnel_runtime_dir(corpus_id)
    try:
        response = send(corpus_id, "ping", {}, timeout=2.0)
    except (ConnectionError, OSError, KaizenDenied):
        return False
    if response.get("status") != "OK":
        return False
    identity = read_identity(runtime_dir)
    if identity is None:
        return True
    try:
        token = (runtime_dir / TOKEN_NAME).read_text(encoding="utf-8").strip()
    except OSError:
        token = None
    return identity_agrees(identity, response, corpus_id, token=token)


def request_shutdown(corpus_id: str, nonce: str | None, *, send: Send) -> dict[str, Any]:
    """Send one shutdown request and convert an unreachable funnel to a coded result."""
    args = {"nonce": nonce} if nonce is not None else {}
    try:
        return send(corpus_id, "shutdown", args, timeout=5.0)
    except (ConnectionError, OSError) as error:
        return {"status": "ERROR", "code": "VECTOR_FUNNEL_NOT_LISTENING", "error": shown_error(error)[:200]}


def registry_funnel_cleared(corpus_id: str) -> bool | None:
    """Return whether the registry pid is clear, or ``None`` when unreadable."""
    from .vector_registry import corpus_row

    try:
        return corpus_row(corpus_id).get("funnel_pid") is None
    except Exception:  # noqa: BLE001 (an unreadable registry is unknown, not cleanup failure)
        return None


def retire_owned_funnel(
    corpus_id: str,
    starts: list[str],
    *,
    request_shutdown_fn: Shutdown,
    registry_check: RegistryCheck,
    exit_wait_seconds: float,
) -> dict[str, Any]:
    """Stop the funnel identified by this block's start labels and verify its cleanup."""
    from .orchestration.children import pid_alive
    from .vector_funnel import PIDFILE_NAME, TOKEN_NAME, read_identity
    from .vector_registry import funnel_runtime_dir

    record: dict[str, Any] = {"corpus_id": corpus_id, "starts": list(starts),
                              "started": False, "shutdown": "none"}
    if not starts:
        return record
    runtime_dir = funnel_runtime_dir(corpus_id)
    identity = read_identity(runtime_dir) or {}
    incumbent = identity.get("start_id")
    if not incumbent or str(incumbent) not in starts:
        record.update({"shutdown": "not_owned", "incumbent_start_id": incumbent,
                       "incumbent_pid": identity.get("pid")})
        return record

    raw_pid = identity.get("pid")
    try:
        pid = int(raw_pid) if isinstance(raw_pid, (int, str)) else None
    except ValueError:
        pid = None
    nonce = str(identity.get("nonce") or "")
    record.update({"started": True, "pid": pid, "nonce": nonce})
    response = request_shutdown_fn(corpus_id, nonce)
    if response.get("status") == "OK":
        record["shutdown"] = "authenticated"
    elif response.get("code") == "VECTOR_FUNNEL_NOT_LISTENING":
        record["shutdown"] = "absent"
    else:
        record.update({"shutdown": "refused", "code": response.get("code")})
        return record

    identity_file = runtime_dir / PIDFILE_NAME
    token_file = runtime_dir / TOKEN_NAME
    deadline = time.monotonic() + exit_wait_seconds
    while True:
        gone = (
            (pid is None or not pid_alive(pid))
            and not identity_file.exists()
            and not token_file.exists()
        )
        if gone or time.monotonic() >= deadline:
            break
        time.sleep(0.2)
    exited = None if pid is None else not pid_alive(pid)
    record["exited"] = exited
    record["cleaned"] = {
        "identity_file": not identity_file.exists(),
        "token_file": not token_file.exists(),
        "registry_row": registry_check(corpus_id),
    }
    record["verified"] = bool(
        exited and record["cleaned"]["identity_file"] and record["cleaned"]["token_file"]
    )
    return record


@contextlib.contextmanager
def funnel_lifecycle(
    corpus_id: str,
    *,
    spawn_ledger: ContextVar[list[str] | None],
    retire: Retire,
) -> Iterator[dict[str, Any]]:
    """Record and retire funnels started inside one explicit lifecycle block."""
    record: dict[str, Any] = {"corpus_id": corpus_id, "starts": [], "started": False,
                              "shutdown": "none"}
    token = spawn_ledger.set([])
    try:
        yield record
    finally:
        starts = spawn_ledger.get() or []
        spawn_ledger.reset(token)
        try:
            record.update(retire(corpus_id, starts))
        except Exception as error:  # noqa: BLE001 (never mask the caller's own outcome)
            record.update({"starts": list(starts), "shutdown": "error",
                           "error": f"{type(error).__name__}: {shown_error(error)}"[:300]})
