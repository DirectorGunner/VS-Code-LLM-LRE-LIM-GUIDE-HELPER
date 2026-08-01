r"""Loopback control channel for the supervisor daemon (v8 M1, plan §D / ledger #19).

Per-OS, owner-only local IPC so the extension/CLI (M8/M14) can drive the daemon:

- Windows: a named pipe ``\\.\pipe\kaizen-<workspace-hash>`` created with an
  owner-only security descriptor via stdlib ctypes (NO pywin32). If pipe creation
  fails, fall back to a loopback TCP listener plus an owner-only token file.
- POSIX: a Unix domain socket at ``<runtime>/control.sock`` chmod 0600, with a
  SO_PEERCRED uid check on every connection. If the workspace path cannot fit
  in the platform's UDS address field, fall back to owner-only loopback TCP.

Wire protocol = JSON-Lines: the client writes one ``{op, args, token, epoch}`` JSON
object terminated by ``\n``; the server replies with one JSON object + ``\n``. Every
request must carry the shared ``token`` (minted at daemon start, stored owner-only under
the runtime dir) or it is rejected with ``DENIED_LOOPBACK_AUTH`` -- this is the auth teeth
the exit criteria (6) assert.

The token file MUST NOT land in a redirected TEMP: ``paths.ensure_runtime_dirs`` rewrites
TEMP/TMP/TMPDIR at import time, so we anchor everything under the repo's own
``AI/work/orchestration/runtime/`` (inside gitignored ``AI/work``), never ``tempfile``.
"""

from __future__ import annotations

from .loopback_support import (
    Any,
    Callable,
    IS_WINDOWS,
    LoopbackServer,
    MAX_LINE_BYTES,
    Path,
    _MAX_DRAIN_BYTES,
    _MAX_LINE_BYTES,
    _OVERSIZE_FRAME,
    _PIPE_BUFFER,
    annotations,
    json,
    os,
    socket,
    struct,
    threading,
    time,
)
from .loopback_transport.client_transport import (
    _client_pipe,
    _client_tcp,
    _client_uds,
    _encode_response,
    _harden_file,
    _payload_too_large,
    _peer_is_owner,
    _pipe_exists,
    _read_control_address,
    _read_line_socket,
    _recv_json_socket,
    pipe_name,
    send_request,
    workspace_hash,
)

if IS_WINDOWS:
    from .loopback_support import _kernel32, ctypes

__all__ = [
    "Any",
    "Callable",
    "IS_WINDOWS",
    "LoopbackServer",
    "MAX_LINE_BYTES",
    "Path",
    "annotations",
    "json",
    "os",
    "pipe_name",
    "send_request",
    "socket",
    "struct",
    "threading",
    "time",
    "workspace_hash",
]
