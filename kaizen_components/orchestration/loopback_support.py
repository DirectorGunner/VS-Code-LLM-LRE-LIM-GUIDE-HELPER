r"""Loopback control channel for the supervisor daemon.

Per-OS, owner-only local IPC so the extension/CLI can drive the daemon:

- Windows: a named pipe ``\\.\pipe\kaizen-<workspace-hash>`` created with an
  owner-only security descriptor via stdlib ctypes (NO pywin32). If pipe creation
  fails, fall back to a loopback TCP listener plus an owner-only token file.
- POSIX: a Unix domain socket at ``<runtime>/control.sock`` chmod 0600, with a
  SO_PEERCRED uid check on every connection. If the workspace path cannot fit
  in the platform's UDS address field, fall back to owner-only loopback TCP.

Wire protocol = JSON-Lines: the client writes one ``{op, args, token, epoch}`` JSON
object terminated by ``\n``; the server replies with one JSON object + ``\n``. Every
request must carry the shared ``token`` (minted at daemon start, stored owner-only under
the runtime dir) or it is rejected with ``DENIED_LOOPBACK_AUTH``, this is the auth teeth
the exit criteria (6) assert.

The token file MUST NOT follow ambient TEMP/TMP/TMPDIR, so every endpoint is anchored under the
project data root's process-owned ``runtime/orchestration/`` plane, never ``tempfile``.
"""

from __future__ import annotations

import json
import os
import socket
import struct
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable, TypeGuard

from kaizen_components.language_text import word
from ..paths import shown_error

IS_WINDOWS = os.name == "nt"


def _public_value(name: str, default: Any) -> Any:
    public_module = sys.modules.get("kaizen_components.orchestration.loopback")
    return getattr(public_module, name, default) if public_module is not None else default

# One request/response line is small (control ops, not payloads); cap to keep a
# hostile client from streaming an unbounded line into memory.
MAX_LINE_BYTES = 1 << 20  # Public transport-frame contract.
_MAX_LINE_BYTES = MAX_LINE_BYTES
_PIPE_BUFFER = 65536
_MAX_DRAIN_BYTES = _MAX_LINE_BYTES
_OVERSIZE_FRAME = object()

# ctypes surface (Windows named pipe with an owner-only DACL). Imported lazily so
# POSIX never touches it and a broken ctypes build degrades to the TCP fallback.
if os.name == "nt":
    import ctypes
    from ctypes import wintypes

    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)

    _kernel32.GetCurrentProcess.argtypes = []
    _kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    _kernel32.LocalFree.argtypes = [wintypes.LPVOID]
    _kernel32.LocalFree.restype = wintypes.LPVOID
    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    _kernel32.CloseHandle.restype = wintypes.BOOL
    _kernel32.ConnectNamedPipe.argtypes = [wintypes.HANDLE, wintypes.LPVOID]
    _kernel32.ConnectNamedPipe.restype = wintypes.BOOL
    _kernel32.DisconnectNamedPipe.argtypes = [wintypes.HANDLE]
    _kernel32.DisconnectNamedPipe.restype = wintypes.BOOL
    _kernel32.ReadFile.argtypes = [
        wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID,
    ]
    _kernel32.ReadFile.restype = wintypes.BOOL
    _kernel32.WriteFile.argtypes = [
        wintypes.HANDLE, wintypes.LPCVOID, wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID,
    ]
    _kernel32.WriteFile.restype = wintypes.BOOL
    _kernel32.FlushFileBuffers.argtypes = [wintypes.HANDLE]
    _kernel32.FlushFileBuffers.restype = wintypes.BOOL
    _kernel32.WaitNamedPipeW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD]
    _kernel32.WaitNamedPipeW.restype = wintypes.BOOL

    INVALID_HANDLE_VALUE = wintypes.HANDLE(-1).value
    PIPE_ACCESS_DUPLEX = 0x00000003
    FILE_FLAG_FIRST_PIPE_INSTANCE = 0x00080000
    PIPE_TYPE_BYTE = 0x00000000
    PIPE_READMODE_BYTE = 0x00000000
    PIPE_WAIT = 0x00000000
    PIPE_UNLIMITED_INSTANCES = 255
    ERROR_PIPE_CONNECTED = 535
    ERROR_BROKEN_PIPE = 109
    ERROR_NO_DATA = 232

    class SECURITY_ATTRIBUTES(ctypes.Structure):
        _fields_ = [
            ("nLength", wintypes.DWORD),
            ("lpSecurityDescriptor", wintypes.LPVOID),
            ("bInheritHandle", wintypes.BOOL),
        ]

    TOKEN_QUERY = 0x0008
    TokenUser = 1

    def _current_user_sid_string() -> str:
        """SID string of the process token's user, for an owner-scoped DACL. The
        creator-owner well-known SID (OW) cannot be assigned as an object owner, so we
        bind the ACE to the concrete user SID instead."""
        _advapi32.OpenProcessToken.argtypes = [
            wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)
        ]
        token = wintypes.HANDLE()
        proc = _kernel32.GetCurrentProcess()
        if not _advapi32.OpenProcessToken(proc, TOKEN_QUERY, ctypes.byref(token)):
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            size = wintypes.DWORD(0)
            _advapi32.GetTokenInformation(token, TokenUser, None, 0, ctypes.byref(size))
            buf = ctypes.create_string_buffer(size.value)
            if not _advapi32.GetTokenInformation(token, TokenUser, buf, size, ctypes.byref(size)):
                raise ctypes.WinError(ctypes.get_last_error())
            # TOKEN_USER = SID_AND_ATTRIBUTES; first pointer-sized field is the PSID.
            sid_ptr = ctypes.cast(buf, ctypes.POINTER(ctypes.c_void_p))[0]
            str_ptr = ctypes.c_wchar_p()
            _advapi32.ConvertSidToStringSidW.argtypes = [
                ctypes.c_void_p, ctypes.POINTER(ctypes.c_wchar_p)
            ]
            if not _advapi32.ConvertSidToStringSidW(sid_ptr, ctypes.byref(str_ptr)):
                raise ctypes.WinError(ctypes.get_last_error())
            try:
                return str(str_ptr.value)
            finally:
                _kernel32.LocalFree(str_ptr)
        finally:
            _kernel32.CloseHandle(token)

    def _owner_only_security_attributes() -> "SECURITY_ATTRIBUTES":
        # DACL grants Generic-All to the current user SID and to SYSTEM (SY) only. No
        # world/authenticated-users ACE -> another user cannot open the pipe.
        sid = _current_user_sid_string()
        sddl = f"D:(A;;GA;;;{sid})(A;;GA;;;SY)"
        psd = wintypes.LPVOID()
        convert = _advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW
        convert.argtypes = [
            wintypes.LPCWSTR,
            wintypes.DWORD,
            ctypes.POINTER(wintypes.LPVOID),
            ctypes.POINTER(wintypes.ULONG),
        ]
        convert.restype = wintypes.BOOL
        if not convert(sddl, 1, ctypes.byref(psd), None):
            raise ctypes.WinError(ctypes.get_last_error())
        sa = SECURITY_ATTRIBUTES()
        sa.nLength = ctypes.sizeof(SECURITY_ATTRIBUTES)
        sa.lpSecurityDescriptor = psd
        sa.bInheritHandle = False
        return sa


def _payload_too_large() -> dict[str, Any]:
    from .loopback_transport.client_transport import _payload_too_large as implementation

    return implementation()


def _encode_response(response: dict[str, Any]) -> bytes:
    from .loopback_transport.client_transport import _encode_response as implementation

    return implementation(response)


def pipe_name(repo_root: Path) -> str:
    from .loopback_transport.client_transport import pipe_name as implementation

    return implementation(repo_root)


def _read_line_socket(conn: socket.socket) -> bytes | object | None:
    from .loopback_transport.client_transport import _read_line_socket as implementation

    return implementation(conn)


def _peer_is_owner(conn: socket.socket) -> bool:
    from .loopback_transport.client_transport import _peer_is_owner as implementation

    return implementation(conn)


def _harden_file(path: Path) -> None:
    from .loopback_transport.client_transport import _harden_file as implementation

    _public_value("_harden_file", implementation)(path)


class LoopbackServer:
    """Owner-only JSON-Lines control server. ``handler(request_dict) -> response_dict``
    runs per connection; auth (token match) is enforced here, before the handler sees it.

    ``transport`` is one of ``pipe`` | ``uds`` | ``tcp`` so status/tests can assert which
    per-OS path is live. The TCP fallback also writes an owner-only ``<runtime>/control.addr``
    with ``host:port`` so a same-user client can find it without a redirected TEMP hop.
    """

    def __init__(
        self,
        repo_root: Path,
        runtime_dir: Path,
        token: str,
        handler: Callable[[dict[str, Any]], dict[str, Any]],
        *,
        keepalive_op: str | None = None,
        keepalive_register: Callable[[dict[str, Any], Callable[[], None]], bool] | None = None,
        keepalive_deregister: Callable[[dict[str, Any], Callable[[], None]], None] | None = None,
    ) -> None:
        """Bind transports, the auth token, the request handler, and the optional keepalive lifecycle.

        ``keepalive_op`` names the single persistent-connection op (CONTRACT ``engine/keepalive``). When a
        request of that op authenticates and the handler returns an OK reply, the connection is NOT closed:
        the serve loop calls ``keepalive_register(request, closer)``; if it returns True the reply is sent
        and the connection parks reading until EOF/error, then ``keepalive_deregister(request, closer)``
        runs. ``closer`` shuts this connection's transport so a same-window replacement can unblock the
        parked read. Every other op keeps the one-request-per-connection transport unchanged.
        """
        self.repo_root = repo_root
        self.runtime_dir = runtime_dir
        self.token = token
        self.handler = handler
        self._keepalive_op = keepalive_op
        self._keepalive_register = keepalive_register
        self._keepalive_deregister = keepalive_deregister
        self.transport: str | None = None
        self.address: str | None = None
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []
        self._sock: socket.socket | None = None
        self._uds_path: Path | None = None
        self._addr_file: Path | None = None
        self._pipe_name: str | None = None

    # --- lifecycle ---------------------------------------------------------

    def start(self) -> None:
        """Per-OS transport order (pipe→tcp on Windows, uds on POSIX); spawns daemon accept thread."""
        if _public_value("IS_WINDOWS", IS_WINDOWS):
            try:
                self._start_pipe()
                return
            except OSError:
                # Named pipe unavailable (rare) -> owner-only loopback TCP + token file.
                self._start_tcp()
                return
        try:
            self._start_uds()
        except OSError:
            # Fall back only when the failed UDS attempt left no endpoint to shadow TCP.
            try:
                (self.runtime_dir / "control.sock").lstat()
            except FileNotFoundError:
                pass
            else:
                raise
            self._start_tcp()

    def stop(self) -> None:
        """Set stop, nudge a pipe accept, join threads, close listeners, and unlink endpoint files."""
        self._stop.set()
        # Socket accepts already wake every 0.5 seconds; only ConnectNamedPipe needs a nudge.
        try:
            if self.transport == "pipe" and self._pipe_name:
                # Open+close our own pipe to release a blocked ConnectNamedPipe.
                try:
                    with open(self._pipe_name, "r+b", buffering=0):
                        pass
                except OSError:
                    pass
        except OSError:
            pass
        for thread in self._threads:
            thread.join(timeout=2.0)
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
        for path in (self._uds_path, self._addr_file):
            if path is not None:
                try:
                    path.unlink()
                except OSError:
                    pass

    # --- transports --------------------------------------------------------

    def _start_uds(self) -> None:
        """Start the owner-only POSIX UDS listener and set socket mode 0600."""
        path = self.runtime_dir / "control.sock"
        try:
            path.unlink()
        except FileNotFoundError:
            pass
        sock = socket.socket(getattr(socket, "AF_UNIX"), socket.SOCK_STREAM)  # POSIX-only family
        bound = False
        try:
            sock.bind(str(path))
            bound = True
            os.chmod(path, 0o600)
            sock.listen(16)
            sock.settimeout(0.5)
        except OSError:
            sock.close()
            if bound:
                try:
                    path.unlink()
                except FileNotFoundError:
                    pass
            raise
        self._sock = sock
        self._uds_path = path
        self.transport = "uds"
        self.address = str(path)
        self._spawn_accept_loop(self._accept_socket_loop)

    def _start_tcp(self) -> None:
        """Start the loopback TCP fallback and publish its owner-only address file."""
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        addr_file = self.runtime_dir / "control.addr"
        addr_touched = False
        try:
            sock.bind(("127.0.0.1", 0))
            sock.listen(16)
            sock.settimeout(0.5)
            host, port = sock.getsockname()
            address = f"{host}:{port}"
            addr_touched = True
            addr_file.write_text(address, encoding="utf-8", newline="\n")
            _harden_file(addr_file)
            self._sock = sock
            self.transport = "tcp"
            self.address = address
            self._addr_file = addr_file
            self._spawn_accept_loop(self._accept_socket_loop)
        except BaseException:
            try:
                sock.close()
            finally:
                try:
                    if addr_touched:
                        addr_file.unlink()
                except FileNotFoundError:
                    pass
                finally:
                    self._sock = None
                    self.transport = None
                    self.address = None
                    self._addr_file = None
            raise

    def _start_pipe(self) -> None:
        """Start the Windows first-instance named-pipe listener with owner-only security."""
        self._pipe_name = pipe_name(self.repo_root)
        self.transport = "pipe"
        self.address = self._pipe_name
        # Validate we can create the first instance before committing to the transport
        # (raises OSError -> caller falls back to TCP).
        handle = self._create_pipe_instance(first=True)
        self._spawn_accept_loop(lambda: self._accept_pipe_loop(handle))

    def _spawn_accept_loop(self, target: Callable[[], None]) -> None:
        thread = threading.Thread(target=target, name="kaizen-loopback", daemon=True)
        thread.start()
        self._threads.append(thread)

    # --- socket (uds/tcp) accept + serve ----------------------------------

    def _accept_socket_loop(self) -> None:
        assert self._sock is not None
        while not self._stop.is_set():
            try:
                conn, _ = self._sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            if self._stop.is_set():
                conn.close()
                break
            if self.transport == "uds" and not _peer_is_owner(conn):
                conn.close()
                continue
            threading.Thread(target=self._serve_socket, args=(conn,), daemon=True).start()

    def _serve_socket(self, conn: socket.socket) -> None:
        try:
            line = _read_line_socket(conn)
            if line is None:
                return
            if not isinstance(line, bytes):  # the oversize frame sentinel
                conn.sendall(_encode_response(_payload_too_large()))
                return
            request, response = self._dispatch_with_request(line)
            if self._is_keepalive(request, response):
                self._serve_keepalive_socket(conn, request, response)
                return
            conn.sendall(_encode_response(response))
        except OSError:
            pass
        finally:
            try:
                conn.close()
            except OSError:
                pass

    def _serve_keepalive_socket(
        self, conn: socket.socket, request: dict[str, Any], response: dict[str, Any]
    ) -> None:
        """Register the window, reply once, then park reading this socket until EOF/error, then deregister.

        The parked read is the persistent-connection exception: no further request is served on this
        connection. ``closer`` shuts the socket down so a same-window replacement (or shutdown) unblocks the
        read. The reply is sent only after a successful register so a rejected duplicate never appears live.
        """
        assert self._keepalive_register is not None

        def closer() -> None:
            try:
                conn.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

        if not self._keepalive_register(request, closer):
            conn.sendall(_encode_response(response))
            return
        try:
            conn.sendall(_encode_response(response))
            conn.settimeout(None)
            while not self._stop.is_set():
                try:
                    if not conn.recv(_PIPE_BUFFER):
                        break
                except OSError:
                    break
        finally:
            if self._keepalive_deregister is not None:
                self._keepalive_deregister(request, closer)

    # --- named pipe accept + serve ----------------------------------------

    def _create_pipe_instance(self, first: bool = False):
        """Create one owner-only byte-mode pipe instance and release its temporary DACL."""
        sa = _owner_only_security_attributes()
        open_mode = PIPE_ACCESS_DUPLEX
        if first:
            open_mode |= FILE_FLAG_FIRST_PIPE_INSTANCE
        create_named_pipe = _kernel32.CreateNamedPipeW
        create_named_pipe.restype = wintypes.HANDLE
        create_named_pipe.argtypes = [
            wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
            wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
        ]
        try:
            handle = create_named_pipe(
                self._pipe_name,
                open_mode,
                PIPE_TYPE_BYTE | PIPE_READMODE_BYTE | PIPE_WAIT,
                PIPE_UNLIMITED_INSTANCES,
                _PIPE_BUFFER,
                _PIPE_BUFFER,
                0,
                ctypes.byref(sa),
            )
        finally:
            _kernel32.LocalFree(sa.lpSecurityDescriptor)
        if handle == INVALID_HANDLE_VALUE:
            raise ctypes.WinError(ctypes.get_last_error())
        return handle

    def _create_pipe_instance_with_retry(self):
        """Create the next listening instance with bounded transient-failure retries."""

        last_error: OSError | None = None
        for attempt in range(5):
            try:
                return self._create_pipe_instance()
            except OSError as error:
                last_error = error
                if self._stop.wait(0.05 * (attempt + 1)):
                    break
        if last_error is not None:
            raise last_error
        raise OSError("named-pipe listener stopped")

    def _accept_pipe_loop(self, first_handle) -> None:
        # Concurrency contract (socket-path parity): the NEXT instance is created
        # BEFORE the connected one is served on a worker thread. Serving inline on the sole instance
        # would starve every other client for the duration of a handler, a parked session/events
        # long-poll (up to 25s, and the idle event pump long-polls back-to-back) would make the pipe
        # non-existent to WaitNamedPipe, so status/observed/timeline polls would flap DAEMON_UNREACHABLE.
        handle = first_handle
        while not self._stop.is_set():
            connected = _kernel32.ConnectNamedPipe(handle, None)
            err = ctypes.get_last_error()
            if not connected and err not in (0, ERROR_PIPE_CONNECTED):
                _close_handle(handle)
                if self._stop.is_set():
                    return
                try:
                    handle = self._create_pipe_instance_with_retry()
                    continue
                except OSError:
                    return
            if self._stop.is_set():
                _close_handle(handle)
                return
            connected_handle = handle
            try:
                handle = self._create_pipe_instance_with_retry()
            except OSError:
                handle = None
            threading.Thread(
                target=self._serve_pipe_connection, args=(connected_handle,), daemon=True
            ).start()
            if handle is None:
                return

    def _serve_pipe_connection(self, handle) -> None:
        try:
            self._serve_pipe(handle)
        finally:
            _kernel32.DisconnectNamedPipe(handle)
            _close_handle(handle)

    def _serve_pipe(self, handle) -> None:
        try:
            line = _read_line_pipe(handle)
            if line is None:
                return
            if not isinstance(line, bytes):  # the oversize frame sentinel
                _write_pipe(handle, _encode_response(_payload_too_large()))
                return
            request, response = self._dispatch_with_request(line)
            if self._is_keepalive(request, response):
                self._serve_keepalive_pipe(handle, request, response)
                return
            _write_pipe(handle, _encode_response(response))
        except OSError:
            pass

    def _serve_keepalive_pipe(self, handle, request: dict[str, Any], response: dict[str, Any]) -> None:
        """Register the window, reply once, then park reading this pipe until EOF/error, then deregister.

        ``closer`` disconnects the pipe instance so a same-window replacement (or shutdown) fails the parked
        ``ReadFile`` and releases the connection thread. The reply is sent only after a successful register.
        """
        assert self._keepalive_register is not None

        def closer() -> None:
            try:
                _kernel32.DisconnectNamedPipe(handle)
            except OSError:
                pass

        if not self._keepalive_register(request, closer):
            _write_pipe(handle, _encode_response(response))
            return
        try:
            _write_pipe(handle, _encode_response(response))
            while not self._stop.is_set():
                if _read_line_pipe(handle) is None:
                    break
        except OSError:
            pass
        finally:
            if self._keepalive_deregister is not None:
                self._keepalive_deregister(request, closer)

    # --- dispatch + auth ---------------------------------------------------

    def _dispatch(self, line: bytes) -> dict[str, Any]:
        """Parses/validates JSON, enforces token auth before handler, wraps handler exceptions."""
        return self._dispatch_with_request(line)[1]

    def _dispatch_with_request(self, line: bytes) -> tuple[dict[str, Any] | None, dict[str, Any]]:
        """Return ``(authenticated_request_or_None, response)`` so a serve loop can detect a keepalive.

        The request is returned only after JSON parse and token auth succeed, so a caller can safely route
        an authenticated ``engine/keepalive`` into the persistent-connection path. Malformed/unauthenticated
        frames return ``(None, denial)`` and keep the one-request-per-connection transport.
        """
        try:
            request = json.loads(line.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return None, {"status": "DENIED", "code": "DENIED_LOOPBACK_MALFORMED"}
        if not isinstance(request, dict):
            return None, {"status": "DENIED", "code": "DENIED_LOOPBACK_MALFORMED"}
        if request.get("token") != self.token:
            return None, {"status": "DENIED", "code": "DENIED_LOOPBACK_AUTH",
                          "required_action": word('runtime.orchestration.required_action.resend_daemons_control_token')}
        try:
            return request, self.handler(request)
        except Exception as error:  # noqa: BLE001 (a handler bug must not kill the accept loop)
            return request, {"status": "ERROR", "code": "ERROR_LOOPBACK_HANDLER", "message": shown_error(error)}

    def _is_keepalive(self, request: dict[str, Any] | None, response: dict[str, Any]) -> TypeGuard[dict[str, Any]]:
        """True when this authenticated request is the OK keepalive op and the lifecycle hooks are wired."""
        return (
            self._keepalive_op is not None
            and self._keepalive_register is not None
            and request is not None
            and request.get("op") == self._keepalive_op
            and response.get("status") == "OK"
        )

# --- client -------------------------------------------------------------------

# --- low-level helpers --------------------------------------------------------

if os.name == "nt":

    def _close_handle(handle) -> None:
        """Close a Windows kernel handle."""
        _kernel32.CloseHandle(handle)

    def _pipe_exists(name: str) -> bool:
        """True when an instance of the named pipe is available for connection within 250ms."""
        # 250ms grace covers the server's instant of no-listening-instance between accepting a
        # connection and creating the next spare (the server pre-creates, so this is microseconds).
        return bool(_kernel32.WaitNamedPipeW(name, 250))

    def _read_line_pipe(handle) -> bytes | object | None:
        """Pipe analogue of _read_line_socket; same tri-state return + oversize drain."""
        buf = b""
        chunk = ctypes.create_string_buffer(_PIPE_BUFFER)
        read = wintypes.DWORD(0)
        while b"\n" not in buf:
            ok = _kernel32.ReadFile(handle, chunk, _PIPE_BUFFER, ctypes.byref(read), None)
            if not ok or read.value == 0:
                return buf.split(b"\n", 1)[0] if buf else None
            buf += chunk.raw[: read.value]
            if len(buf) > _MAX_LINE_BYTES:
                drained = 0
                while b"\n" not in chunk.raw[: read.value] and drained < _MAX_DRAIN_BYTES:
                    ok = _kernel32.ReadFile(handle, chunk, _PIPE_BUFFER, ctypes.byref(read), None)
                    if not ok or read.value == 0:
                        break
                    drained += read.value
                return _OVERSIZE_FRAME
        return buf.split(b"\n", 1)[0]

    def _write_pipe(handle, data: bytes) -> None:
        """Write and flush one response frame to a Windows named pipe."""
        written = wintypes.DWORD(0)
        if not _kernel32.WriteFile(handle, data, len(data), ctypes.byref(written), None) \
                or written.value != len(data):
            raise ctypes.WinError(ctypes.get_last_error())
        if not _kernel32.FlushFileBuffers(handle):
            raise ctypes.WinError(ctypes.get_last_error())
