"""Process-first availability for the exact selected local llama.cpp executable."""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from . import local_listener_observation as listeners
from .paths import shown_error
from . import local_process_observation as processes


class RuntimeUnavailable(RuntimeError):
    def __init__(self, state: str, reason: str):
        self.state = state
        super().__init__(f"llama_cpp {state}: {reason}")


@dataclass(frozen=True)
class Selection:
    devroot: Path
    base_url: str
    executable: Path
    fingerprint: str
    profile: dict


@dataclass(frozen=True)
class Availability:
    selection: Selection
    process: processes.ProcessIdentity
    request_base_url: str = ""


def selection(devroot: Path) -> Selection:
    """Freeze a bounded installed profile and executable identity without contacting a runtime."""

    path = devroot / "llama.cpp" / "active.json"
    try:
        if path.is_symlink() or not 1 < path.stat().st_size <= 65536:
            raise ValueError("active profile must be a bounded physical file")
        raw = path.read_bytes()
        if len(raw) > 65536:
            raise ValueError("active profile grew beyond its bound")
        profile = json.loads(raw)
        if not isinstance(profile, dict) or profile.get("runtime") != "llama.cpp" or profile.get("active") is not True:
            raise ValueError("active profile must select llama.cpp")
        if profile.get("schema_version") != 1 or not isinstance(profile.get("selection_id"), str) or not profile["selection_id"]:
            raise ValueError("active profile requires schema_version 1 and a selection_id")
        base = profile.get("base_url")
        if not isinstance(base, str):
            raise ValueError("active profile requires a base_url")
        parsed = urlsplit(base)
        if (parsed.scheme != "http" or parsed.hostname not in ("127.0.0.1", "::1", "localhost")
                or parsed.username is not None or parsed.password is not None or parsed.query or parsed.fragment
                or parsed.path.rstrip("/") != "/v1" or parsed.port is None or not 1 <= parsed.port <= 65535):
            raise ValueError("active profile requires unauthenticated loopback HTTP /v1 with an explicit port")
        value = profile.get("executable", profile.get("server_executable"))
        if not isinstance(value, str) or not Path(value).is_absolute():
            raise ValueError("active profile requires an absolute executable")
        executable = Path(value)
        physical = executable.resolve(strict=True)
        physical.relative_to((devroot / "llama.cpp").resolve(strict=True))
        if (executable.is_symlink() or not executable.is_file()
                or os.path.normcase(os.path.abspath(executable)) != os.path.normcase(str(physical))):
            raise ValueError("selected executable must be a physical installed file")
        stat = executable.stat()
        stamp = f"{stat.st_dev}:{stat.st_ino}:{stat.st_size}:{stat.st_mtime_ns}"
    except (OSError, ValueError, TypeError) as error:
        raise RuntimeUnavailable("unknown", f"active profile unavailable: {shown_error(error)}") from error
    return Selection(devroot, base.rstrip("/"), physical, hashlib.sha256(raw + stamp.encode()).hexdigest(), profile)


def verify(current: Availability, *, listener: bool = True) -> None:
    """Reject process reuse, exit, selection changes, or lost listener ownership."""

    if selection(current.selection.devroot).fingerprint != current.selection.fingerprint:
        raise RuntimeUnavailable("unknown", "active profile or executable changed during discovery")
    try:
        if processes.capture(current.process.pid) != current.process:
            raise RuntimeUnavailable("unknown", "process exited or its identity changed during discovery")
        if listener:
            endpoint = urlsplit(current.request_base_url or current.selection.base_url)
            host, port = endpoint.hostname, endpoint.port
            assert host is not None and port is not None
            owners = listeners.listener_pids(host, port, (current.process.pid,))
            if current.process.pid not in owners:
                raise RuntimeUnavailable("not_ready", "selected process no longer owns the configured listener")
    except OSError as error:
        raise RuntimeUnavailable("unknown", shown_error(error)) from error


def require_running(devroot: Path, *, base_url: str | None = None) -> Availability:
    """Stopped or unreadable process state exits before any listener or HTTP inspection."""

    selected = selection(devroot)
    if base_url is not None and selected.base_url != base_url.rstrip("/"):
        raise RuntimeUnavailable("unknown", "endpoint does not match the selected active profile")
    try:
        matches = processes.selected_processes(selected.executable)
        if not matches:
            raise RuntimeUnavailable("stopped", "selected executable is not running; listener and HTTP checks were skipped")
        # Re-read identities before the first listener observation, including the single-process case.
        for process in matches:
            verify(Availability(selected, process), listener=False)
        endpoint = urlsplit(selected.base_url)
        hostname, port = endpoint.hostname, endpoint.port
        assert hostname is not None and port is not None
        hosts = ("127.0.0.1", "::1") if hostname == "localhost" else (hostname,)
        for host in hosts:
            owners = listeners.listener_pids(host, port, tuple(item.pid for item in matches))
            eligible = [item for item in matches if item.pid in owners]
            if not eligible:
                continue
            if len(eligible) != 1:
                raise RuntimeUnavailable("unknown", "multiple selected processes own the configured listener")
            address = f"[{host}]:{endpoint.port}" if ":" in host else f"{host}:{endpoint.port}"
            base = urlunsplit((endpoint.scheme, address, endpoint.path, "", ""))
            result = Availability(selected, eligible[0], base)
            verify(result, listener=False)
            return result
        raise RuntimeUnavailable("not_ready", "selected process does not own the configured listener")
    except OSError as error:
        raise RuntimeUnavailable("unknown", shown_error(error)) from error
