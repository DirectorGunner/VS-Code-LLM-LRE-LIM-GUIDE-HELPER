"""Codex response and cross-process lease support."""

from kaizen_components.json_text import json_text
from .codex_protocol_support import (
    Any,
    Mapping,
    Path,
    children,
    contextmanager,
    json,
    os,
    threading,
)
from ...folder_creation import make_folder

def _as_response_body(result: dict[str, Any]) -> dict[str, Any]:
    """A server-request answer is either a JSON-RPC ``result`` or ``error`` member. When the answerer
    returns a dict already shaped as {"error": ...} pass it through; otherwise wrap as ``result``."""
    if isinstance(result, dict) and "error" in result and set(result.keys()) == {"error"}:
        return {"error": result["error"]}
    return {"result": result}


# --- thread lease (single-controller arbitration) ----------------------------------------------

_LEASE_THREAD_LOCKS: dict[str, threading.Lock] = {}
_LEASE_THREAD_LOCKS_GUARD = threading.Lock()


def _lease_thread_lock(path: Path) -> threading.Lock:
    """Return the process-local half of the per-registry serialization lock."""

    key = os.path.normcase(str(path.resolve()))
    with _LEASE_THREAD_LOCKS_GUARD:
        return _LEASE_THREAD_LOCKS.setdefault(key, threading.Lock())


@contextmanager
def _lease_file_lock(path: Path):
    """Hold a blocking cross-process advisory lock for one lease-registry transaction."""

    make_folder(path.parent)
    handle = path.open("a+b")
    try:
        if handle.seek(0, os.SEEK_END) == 0:
            handle.write(b"\0")
            handle.flush()
        handle.seek(0)
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            handle.seek(0)
            if os.name == "nt":
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    finally:
        handle.close()

class _LeaseRegistry:
    """Per-threadId lease file under the supervisor runtime dir: ``{threadId: {pid, nonce}}``. The
    app-server has NO thread lock (P-B 2c), so the ORCHESTRATOR owns arbitration. resume() with a lease
    held by a LIVE pid on a DIFFERENT nonce refuses (detect-and-refuse); a dead owner is reclaimed."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock_path = path.with_name(f"{path.name}.lock")
        self._thread_lock = _lease_thread_lock(path)

    @contextmanager
    def _transaction(self):
        with self._thread_lock:
            with _lease_file_lock(self._lock_path):
                yield

    def _load(self) -> dict[str, dict[str, Any]]:
        if not self.path.is_file():
            return {}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (ValueError, OSError):
            return {}

    def _store(self, registry: dict[str, dict[str, Any]]) -> None:
        make_folder(self.path.parent)
        self.path.write_text(json_text(registry), encoding="utf-8", newline="\n")

    def held_by_live_other(self, thread_id: str, nonce: str) -> dict[str, Any] | None:
        """Return the current lease iff a DIFFERENT live controller holds it, else None (free/dead/ours)."""
        with self._transaction():
            owner = self._load().get(thread_id)
            if owner is None:
                return None
            try:
                owner_pid = int(owner.get("pid", 0))
            except (TypeError, ValueError):
                owner_pid = 0
            owner_nonce = str(owner.get("nonce", ""))
            if owner_nonce == nonce:
                return None  # our own lease
            if children.pid_alive(owner_pid):
                return dict(owner)
            return None  # dead owner -> reclaimable

    def acquire(self, thread_id: str, pid: int, nonce: str) -> tuple[dict[str, Any] | None, bool]:
        """Atomically refuse a live foreign owner or store this owner; report dead-owner reclamation."""

        with self._transaction():
            registry = self._load()
            owner = registry.get(thread_id)
            owner_nonce = str(owner.get("nonce", "")) if isinstance(owner, Mapping) else ""
            try:
                owner_pid = int(owner.get("pid", 0)) if isinstance(owner, Mapping) else 0
            except (TypeError, ValueError):
                owner_pid = 0
            if owner is not None and owner_nonce != nonce and children.pid_alive(owner_pid):
                return dict(owner), False
            reclaimed = owner is not None and owner_nonce != nonce
            registry[thread_id] = {"pid": pid, "nonce": nonce}
            self._store(registry)
            return None, reclaimed

    def release(self, thread_id: str, nonce: str) -> None:
        with self._transaction():
            registry = self._load()
            owner = registry.get(thread_id)
            if owner is not None and str(owner.get("nonce", "")) == nonce:
                registry.pop(thread_id, None)
                self._store(registry)


# --- adapter -----------------------------------------------------------------------------------


__all__ = [
    "_LEASE_THREAD_LOCKS",
    "_LEASE_THREAD_LOCKS_GUARD",
    "_LeaseRegistry",
    "_as_response_body",
    "_lease_file_lock",
    "_lease_thread_lock",
]
