"""Machine-wide fleet ownership, held by an OS lock for the database handle's lifetime."""

from __future__ import annotations

from kaizen_components.json_text import json_text
from kaizen_components.language_text import word

import json
import os
import threading
from pathlib import Path
from typing import Any

from ..denials import KaizenDenied
from ..paths import RUNTIME_ROOT, TOOL_ROOT
from ..orchestration.workspace_path_authority import WorkspacePathAuthority, WorkspacePathError
from .store_support import _now

HOLDER_PATH = RUNTIME_ROOT / "fleet" / "holder.json"
_HOLDER_MAX_BYTES = 4096
_HELD: dict[Path, tuple[int, str, Any, WorkspacePathAuthority]] = {}
_LOCAL_LOCK = threading.RLock()


def _path(path: Path | None) -> Path:
    return Path(path if path is not None else HOLDER_PATH).absolute()


def _relative(path: Path) -> str:
    return path.relative_to(TOOL_ROOT).as_posix()


def read_holder(path: Path | None = None) -> dict[str, Any] | None:
    """Read one bounded, physical holder record without creating state."""
    target = _path(path)
    try:
        with WorkspacePathAuthority(TOOL_ROOT) as authority:
            stable = authority.read(_relative(target), _HOLDER_MAX_BYTES)
        data = json.loads(stable.data.decode("utf-8"))
    except (OSError, ValueError, WorkspacePathError):
        return None
    if not isinstance(data, dict) or type(data.get("pid")) is not int or data["pid"] <= 0 \
            or not isinstance(data.get("nonce"), str) or not data["nonce"]:
        return None
    return data


def live_holder(path: Path | None = None) -> dict[str, Any] | None:
    """Authenticate routing by the holder's pid and nonce in its private daemon pidfile."""
    from ..orchestration import children

    record = read_holder(path)
    if record is None or not children.pid_alive(record["pid"]):
        return None
    try:
        data_root = Path(record["data_root"])
        runtime = Path(record["runtime_dir"])
        if not data_root.is_absolute() or runtime != data_root / "runtime/orchestration/runtime":
            return None
        declared = os.environ.get("DEVROOT")
        if data_root != TOOL_ROOT and (not declared or not data_root.is_relative_to(Path(declared).resolve())):
            return None
        with WorkspacePathAuthority(data_root) as authority:
            stable = authority.read("runtime/orchestration/runtime/supervisor.pid", _HOLDER_MAX_BYTES)
        identity = json.loads(stable.data.decode("utf-8"))
        if identity.get("pid") != record["pid"] or identity.get("nonce") != record["nonce"]:
            return None
    except (KeyError, TypeError, ValueError, OSError, WorkspacePathError):
        return None
    return record


def holder_is_live(path: Path | None = None) -> bool:
    return live_holder(path) is not None


def acquire_store_lock(path: Path | None = None):
    """Exclude both daemon and break-glass writers until the returned release function is called."""
    target = _path(path)
    authority = WorkspacePathAuthority(TOOL_ROOT)
    try:
        authority.ensure_directory(_relative(target.parent))
        lock = authority.acquire_process_lock(_relative(target.with_suffix(".lock")))
    except BaseException as error:
        authority.close()
        if isinstance(error, (OSError, WorkspacePathError)):
            raise KaizenDenied("DENIED_FLEET_DAEMON_LIVE", {
                "required_action": word('runtime.manage.fleet_messages.holder.lock'),
            }, exit_code=2) from error
        raise

    def release():
        try:
            lock.close()
        finally:
            authority.close()

    return authority, release


def claim_holder(*, pid: int, nonce: str, data_root: Path, runtime_dir: Path,
                 path: Path | None = None) -> Path:
    """Claim before opening fleet.db; an OS lock, not pid inference, excludes a competing opener."""
    target = _path(path)
    with _LOCAL_LOCK:
        if target in _HELD:
            raise KaizenDenied("DENIED_FLEET_DAEMON_LIVE", {
                "required_action": word('runtime.fleet.required_action.route_fleet_operations_through'),
            }, exit_code=2)
        authority, release = acquire_store_lock(target)
        try:
            record = {"pid": pid, "nonce": nonce, "started_at": _now(),
                      "data_root": str(Path(data_root).resolve()), "runtime_dir": str(Path(runtime_dir).resolve())}
            relative = _relative(target)
            previous = authority.read(relative, _HOLDER_MAX_BYTES) if authority.identity(relative) else None
            payload = json_text(record, sort_keys=True).encode("utf-8")
            authority.atomic_replace(relative, payload, expected=previous, max_bytes=_HOLDER_MAX_BYTES)
        except BaseException:
            release()
            raise
        _HELD[target] = (pid, nonce, release, authority)
    return target


def release_holder(*, pid: int, nonce: str, path: Path | None = None) -> bool:
    """Release only this process's retained claim after its database handle has closed."""
    target = _path(path)
    with _LOCAL_LOCK:
        held = _HELD.get(target)
        if held is None or held[:2] != (pid, nonce):
            return False
        _, _, release, authority = _HELD.pop(target)
        try:
            stable = authority.read(_relative(target), _HOLDER_MAX_BYTES)
            record = json.loads(stable.data.decode("utf-8"))
            if (record.get("pid"), record.get("nonce")) != (pid, nonce):
                return False
            return authority.unlink_exact(_relative(target), sha256=stable.sha256,
                                          size=stable.size, max_bytes=_HOLDER_MAX_BYTES)
        finally:
            release()


__all__ = ["HOLDER_PATH", "acquire_store_lock", "claim_holder", "holder_is_live", "live_holder",
           "read_holder", "release_holder"]
