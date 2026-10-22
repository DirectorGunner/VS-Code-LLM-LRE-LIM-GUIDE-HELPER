"""Bounded top-level function fragments for kaizen_components.orchestration.loopback."""

from __future__ import annotations

from typing import Any
from pathlib import Path

from kaizen_components.json_text import json_text
from ..loopback_support import (
    IS_WINDOWS,
    _MAX_DRAIN_BYTES,
    _MAX_LINE_BYTES,
    _OVERSIZE_FRAME,
    _PIPE_BUFFER,
    json,
    os,
    socket,
    struct,
    time,
)
def _payload_too_large() -> dict[str, Any]:
    """Canonical PAYLOAD_TOO_LARGE refusal frame (constant shape)."""
    return {"status": "DENIED", "code": "PAYLOAD_TOO_LARGE", "retryable": False,
            "limit_bytes": _MAX_LINE_BYTES}
def _encode_response(response: dict[str, Any]) -> bytes:
    """Serialize one bounded JSON-Lines response; never emit a frame the peer cannot replay."""
    try:
        payload = (json_text(response) + "\n").encode("utf-8")
    except (TypeError, ValueError):
        payload = (json_text({"status": "ERROR", "code": "ERROR_LOOPBACK_RESPONSE"}) + "\n").encode("utf-8")
    if len(payload) > _MAX_LINE_BYTES:
        return (json_text(_payload_too_large()) + "\n").encode("utf-8")
    return payload
def workspace_hash(repo_root: Path) -> str:
    """Stable per-workspace id for the pipe name / socket, derived from the resolved root the server is built
    for (a supervisor's project data root, a vector funnel's shard), so two projects, clones or corpora never collide."""
    import hashlib

    text = str(repo_root.resolve()).lower() if IS_WINDOWS else str(repo_root.resolve())
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
def pipe_name(repo_root: Path) -> str:
    """Return `\\\\.\\pipe\\kaizen-<hash>` for the workspace."""
    return rf"\\.\pipe\kaizen-{workspace_hash(repo_root)}"
def _pipe_exists(name: str) -> bool:
    if not IS_WINDOWS:
        return False
    from kaizen_components.orchestration import loopback_support

    return bool(loopback_support._kernel32.WaitNamedPipeW(name, 250))
def send_request(
    repo_root: Path,
    runtime_dir: Path,
    request: dict[str, Any],
    *,
    timeout: float = 5.0,
) -> dict[str, Any]:
    """Loopback client used by ``daemon status`` and tests. Resolves the live transport
    (pipe -> uds -> tcp) and returns the parsed response. Raises ``ConnectionError`` when
    no daemon is listening (clean 'not running' path for exit criterion status)."""
    payload = (json_text(request) + "\n").encode("utf-8")
    if len(payload) > _MAX_LINE_BYTES:
        return _payload_too_large()
    if IS_WINDOWS:
        name = pipe_name(repo_root)
        if _pipe_exists(name):
            return _client_pipe(name, payload, timeout)
        addr_file = runtime_dir / "control.addr"
        if addr_file.is_file():
            host, port_number = _read_control_address(addr_file)
            return _client_tcp(host, port_number, payload, timeout)
        raise ConnectionError("no loopback transport (pipe/addr) present")
    sock_path = runtime_dir / "control.sock"
    if sock_path.exists():
        return _client_uds(sock_path, payload, timeout)
    addr_file = runtime_dir / "control.addr"
    if addr_file.is_file():
        host, port_number = _read_control_address(addr_file)
        return _client_tcp(host, port_number, payload, timeout)
    raise ConnectionError("no loopback transport (uds/addr) present")
def _read_control_address(path: Path) -> tuple[str, int]:
    """Read one exact loopback TCP address from the owner-only endpoint file."""
    try:
        host, port = path.read_text(encoding="utf-8").strip().rsplit(":", 1)
        port_number = int(port)
    except (OSError, ValueError) as error:
        raise ConnectionError("invalid loopback address file") from error
    if host != "127.0.0.1" or not 1 <= port_number <= 65_535:
        raise ConnectionError("invalid loopback address file")
    return host, port_number
def _client_uds(path: Path, payload: bytes, timeout: float) -> dict[str, Any]:
    with socket.socket(getattr(socket, "AF_UNIX"), socket.SOCK_STREAM) as sock:  # POSIX-only family
        sock.settimeout(timeout)
        sock.connect(str(path))
        sock.sendall(payload)
        return _recv_json_socket(sock)
def _client_tcp(host: str, port: int, payload: bytes, timeout: float) -> dict[str, Any]:
    with socket.create_connection((host, port), timeout=timeout) as sock:
        sock.settimeout(timeout)
        sock.sendall(payload)
        return _recv_json_socket(sock)
def _client_pipe(name: str, payload: bytes, timeout: float) -> dict[str, Any]:
    # Nonblocking pipe I/O keeps the whole open/write/read exchange under one deadline.
    deadline = time.monotonic() + timeout
    last_err: OSError | None = None
    while time.monotonic() < deadline:
        try:
            fh = open(name, "r+b", buffering=0)
        except OSError as error:
            last_err = error
            time.sleep(0.05)
            continue
        try:
            os.set_blocking(fh.fileno(), False)
            sent = 0
            while sent < len(payload):
                if time.monotonic() >= deadline:
                    raise TimeoutError("named-pipe request timed out during write")
                try:
                    count = fh.write(payload[sent:])
                except BlockingIOError:
                    count = None
                if count:
                    sent += count
                else:
                    time.sleep(0.01)
            buf = b""
            while b"\n" not in buf:
                if time.monotonic() >= deadline:
                    raise TimeoutError("named-pipe request timed out awaiting response")
                try:
                    chunk = fh.read(_PIPE_BUFFER)
                except BlockingIOError:
                    chunk = None
                if chunk is None:
                    time.sleep(0.01)
                    continue
                if not chunk:
                    break
                buf += chunk
                if len(buf) > _MAX_LINE_BYTES:
                    break
            if len(buf) > _MAX_LINE_BYTES:
                return _payload_too_large()
            if b"\n" not in buf:
                raise ConnectionError("named-pipe response ended before a complete frame")
            try:
                return json.loads(buf.split(b"\n", 1)[0].decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as error:
                raise ConnectionError("named-pipe response was invalid") from error
        finally:
            fh.close()
    raise ConnectionError(f"named pipe not reachable: {last_err}")
def _read_line_socket(conn: socket.socket) -> bytes | object | None:
    """Reads one bounded newline frame; returns bytes/_OVERSIZE_FRAME/None; ~2MiB absorb ceiling."""
    conn.settimeout(5.0)
    buf = b""
    while b"\n" not in buf:
        try:
            chunk = conn.recv(4096)
        except socket.timeout:
            return None
        if not chunk:
            return None
        buf += chunk
        if len(buf) > _MAX_LINE_BYTES:
            drained = len(buf)
            while b"\n" not in chunk and drained < _MAX_DRAIN_BYTES:
                try:
                    chunk = conn.recv(min(4096, _MAX_DRAIN_BYTES - drained))
                except socket.timeout:
                    break
                if not chunk:
                    break
                drained += len(chunk)
            return _OVERSIZE_FRAME
    return buf.split(b"\n", 1)[0]
def _recv_json_socket(sock: socket.socket) -> dict[str, Any]:
    """Client bounded read+parse of one response line; can raise on truncation."""
    buf = b""
    while b"\n" not in buf:
        chunk = sock.recv(4096)
        if not chunk:
            break
        buf += chunk
        if len(buf) > _MAX_LINE_BYTES:
            return _payload_too_large()
    if b"\n" not in buf:
        raise ConnectionError("loopback response ended before a complete frame")
    try:
        return json.loads(buf.split(b"\n", 1)[0].decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ConnectionError("loopback response was invalid") from error
def _peer_is_owner(conn: socket.socket) -> bool:
    """UDS peer-cred uid check (Linux SO_PEERCRED). Non-Linux POSIX without the option
    falls back to the 0600 mode already set on the socket path."""
    try:
        creds = conn.getsockopt(socket.SOL_SOCKET, getattr(socket, "SO_PEERCRED"), struct.calcsize("3i"))
        _pid, uid, _gid = struct.unpack("3i", creds)
        return uid == getattr(os, "getuid")()
    except (OSError, AttributeError):
        return True
def _harden_file(path: Path) -> None:
    """POSIX chmod 0600; Windows no-op (token secrecy + the untracked runtime/ folder are the gate)."""
    if IS_WINDOWS:
        # Best-effort ACL lockdown; the token's secrecy is the real gate. icacls is
        # avoided (subprocess in a control path); the file sits under the untracked runtime/ folder.
        return
    os.chmod(path, 0o600)
