"""P0 bounded JSON-Lines loopback contracts.

Composes the 1 MiB frame bound on shard-id enumeration from ``tests/paged_enumeration_cases`` so it
runs in this (platform) lane; the subpackage exists because ``tests/lane_manifest.py`` validates root
module ownership at import.
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import socket
import stat
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from kaizen_components import vector_funnel
from kaizen_components.orchestration import loopback
from tests._fixture_isolation import guard_path, temp_test_root
from tests.paged_enumeration_cases.frame_bound import IdFrameBoundTest

__all__ = ["IdFrameBoundTest"]


class LoopbackFrameLimitTest(unittest.TestCase):
    def test_client_refuses_oversize_before_transport_lookup(self) -> None:
        result = loopback.send_request(
            Path("D:/does-not-need-to-exist"),
            Path("D:/does-not-need-to-exist/runtime"),
            {"op": "test", "args": {"text": "é" * loopback._MAX_LINE_BYTES}},
        )
        self.assertEqual(result, {
            "status": "DENIED",
            "code": "PAYLOAD_TOO_LARGE",
            "retryable": False,
            "limit_bytes": loopback._MAX_LINE_BYTES,
        })

    def test_oversize_response_is_replaced_by_minimal_denial(self) -> None:
        payload = loopback._encode_response({"status": "OK", "body": "x" * loopback._MAX_LINE_BYTES})
        self.assertLessEqual(len(payload), loopback._MAX_LINE_BYTES)
        self.assertEqual(json.loads(payload), loopback._payload_too_large())

    def test_exact_limit_line_is_accepted_and_plus_one_is_oversize(self) -> None:
        def read(payload: bytes):
            server, client = socket.socketpair()
            try:
                sender = threading.Thread(target=client.sendall, args=(payload,))
                sender.start()
                value = loopback._read_line_socket(server)
                sender.join(timeout=2.0)
                self.assertFalse(sender.is_alive(), "socket sender did not terminate")
                return value
            finally:
                server.close()
                client.close()

        exact = b"x" * (loopback._MAX_LINE_BYTES - 1) + b"\n"
        self.assertEqual(len(read(exact)), loopback._MAX_LINE_BYTES - 1)
        too_large = b"x" * loopback._MAX_LINE_BYTES + b"\n"
        self.assertIs(read(too_large), loopback._OVERSIZE_FRAME)

    def test_oversize_server_request_never_reaches_handler(self) -> None:
        calls: list[dict] = []
        server = loopback.LoopbackServer(Path("D:/repo"), Path("D:/runtime"), "token", calls.append)
        accepted, client = socket.socketpair()
        worker = threading.Thread(target=server._serve_socket, args=(accepted,))
        worker.start()
        try:
            client.settimeout(5.0)
            client.sendall(b"x" * loopback._MAX_LINE_BYTES + b"\n")
            response = b""
            while b"\n" not in response:
                response += client.recv(4096)
            self.assertEqual(json.loads(response), loopback._payload_too_large())
            self.assertEqual(calls, [])
        finally:
            client.close()
            worker.join(timeout=5.0)
        self.assertFalse(worker.is_alive(), "loopback worker did not terminate")


@unittest.skipUnless(loopback.IS_WINDOWS, "Windows named-pipe liveness")
class PipeExistsTest(unittest.TestCase):
    def test_wait_failure_is_not_reclassified_by_stale_last_error(self) -> None:
        with mock.patch.object(loopback._kernel32, "WaitNamedPipeW", return_value=False), \
             mock.patch.object(loopback.ctypes, "get_last_error", return_value=0):
            self.assertFalse(loopback._pipe_exists(r"\\.\pipe\missing"))


class LoopbackFairnessTest(unittest.TestCase):
    @unittest.skipIf(loopback.IS_WINDOWS or not hasattr(socket, "AF_UNIX"), "POSIX UDS path limit")
    def test_overlong_uds_path_falls_back_to_advertised_tcp(self) -> None:
        scratch_root = self.enterContext(temp_test_root(prefix="loopback-fallback-"))
        runtime = scratch_root / ("u" * 160)
        runtime.mkdir()
        self.assertGreater(len(os.fsencode(runtime / "control.sock")), 108)
        server = loopback.LoopbackServer(
            scratch_root,
            runtime,
            "token",
            lambda request: {"status": "OK", "op": request.get("op")},
        )
        try:
            server.start()
            self.assertEqual(server.transport, "tcp")
            self.assertFalse((runtime / "control.sock").exists())
            self.assertTrue((runtime / "control.addr").is_file())
            self.assertEqual(
                loopback.send_request(
                    scratch_root,
                    runtime,
                    {"op": "ping", "token": "token"},
                    timeout=2.0,
                ),
                {"status": "OK", "op": "ping"},
            )
        finally:
            server.stop()

    def test_failed_uds_bind_preserves_foreign_endpoint_and_refuses_tcp_fallback(self) -> None:
        scratch_root = self.enterContext(temp_test_root(prefix="loopback-foreign-"))
        runtime = scratch_root / "runtime"
        runtime.mkdir()
        socket_path = runtime / "control.sock"
        server = loopback.LoopbackServer(scratch_root, runtime, "token", lambda request: request)
        fake_sock = mock.Mock()

        def fail_bind(_path: str) -> None:
            socket_path.write_text("foreign", encoding="utf-8")
            raise OSError("endpoint claimed before bind")

        fake_sock.bind.side_effect = fail_bind
        try:
            with mock.patch.object(loopback, "IS_WINDOWS", False), \
                 mock.patch.object(loopback.socket, "AF_UNIX", 1, create=True), \
                 mock.patch.object(loopback.socket, "socket", return_value=fake_sock), \
                 mock.patch.object(server, "_start_tcp") as start_tcp:
                with self.assertRaisesRegex(OSError, "endpoint claimed"):
                    server.start()
            self.assertEqual(socket_path.read_text(encoding="utf-8"), "foreign")
            fake_sock.close.assert_called_once_with()
            start_tcp.assert_not_called()
        finally:
            server.stop()

    def test_control_address_rejects_non_loopback_hosts_and_invalid_ports(self) -> None:
        scratch_root = self.enterContext(temp_test_root(prefix="loopback-address-"))
        runtime = scratch_root / "runtime"
        runtime.mkdir()
        with mock.patch.object(loopback, "IS_WINDOWS", False), \
             mock.patch.object(loopback, "_client_tcp") as client:
            for address in ("localhost:1234", "192.0.2.1:1234", "127.0.0.1:0", "127.0.0.1:65536"):
                with self.subTest(address=address):
                    (runtime / "control.addr").write_text(address, encoding="utf-8")
                    with self.assertRaisesRegex(ConnectionError, "invalid loopback address file"):
                        loopback.send_request(scratch_root, runtime, {"op": "ping", "token": "token"})
            client.assert_not_called()

    def test_tcp_hardening_failure_closes_listener_removes_address_and_resets_state(self) -> None:
        scratch_root = self.enterContext(temp_test_root(prefix="loopback-tcp-hardening-"))
        runtime = scratch_root / "runtime"
        runtime.mkdir()
        server = loopback.LoopbackServer(scratch_root, runtime, "token", lambda request: request)
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            with mock.patch.object(loopback.socket, "socket", return_value=listener), \
                 mock.patch.object(loopback, "_harden_file", side_effect=OSError("hardening failed")):
                with self.assertRaisesRegex(OSError, "hardening failed"):
                    server._start_tcp()
            self.assertEqual(listener.fileno(), -1)
            self.assertFalse((runtime / "control.addr").exists())
            self.assertIsNone(server._sock)
            self.assertIsNone(server._addr_file)
            self.assertIsNone(server.transport)
            self.assertIsNone(server.address)
        finally:
            server.stop()

    def test_tcp_thread_start_failure_closes_listener_removes_address_and_resets_state(self) -> None:
        scratch_root = self.enterContext(temp_test_root(prefix="loopback-tcp-thread-"))
        runtime = scratch_root / "runtime"
        runtime.mkdir()
        server = loopback.LoopbackServer(scratch_root, runtime, "token", lambda request: request)
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            with mock.patch.object(loopback.socket, "socket", return_value=listener), \
                 mock.patch.object(server, "_spawn_accept_loop", side_effect=RuntimeError("thread failed")):
                with self.assertRaisesRegex(RuntimeError, "thread failed"):
                    server._start_tcp()
            self.assertEqual(listener.fileno(), -1)
            self.assertFalse((runtime / "control.addr").exists())
            self.assertIsNone(server._sock)
            self.assertIsNone(server._addr_file)
            self.assertIsNone(server.transport)
            self.assertIsNone(server.address)
        finally:
            server.stop()

    def test_two_parked_long_polls_do_not_starve_control_request(self) -> None:
        scratch_root = self.enterContext(temp_test_root(prefix="loopback-p0-"))
        runtime = scratch_root / "AI" / "runtime" / "orchestration" / "runtime"
        runtime.mkdir(parents=True)
        release = threading.Event()
        two_parked = threading.Event()
        lock = threading.Lock()
        parked = 0

        def handler(request: dict) -> dict:
            nonlocal parked
            if request.get("op") != "session/events":
                return {"status": "OK", "control": True}
            with lock:
                parked += 1
                if parked == 2:
                    two_parked.set()
            release.wait(3.0)
            return {"status": "OK", "events": []}

        server = loopback.LoopbackServer(scratch_root, runtime, "token", handler)
        poll_results: list[dict] = []
        poll_threads = [
            threading.Thread(
                target=lambda: poll_results.append(loopback.send_request(
                    scratch_root,
                    runtime,
                    {"op": "session/events", "args": {}, "token": "token"},
                    timeout=5.0,
                )),
            )
            for _ in range(2)
        ]
        try:
            server.start()
            for thread in poll_threads:
                thread.start()
            self.assertTrue(two_parked.wait(2.0), "two long polls did not park concurrently")
            started = time.perf_counter()
            control = loopback.send_request(
                scratch_root,
                runtime,
                {"op": "status", "args": {}, "token": "token"},
                timeout=2.0,
            )
            elapsed = time.perf_counter() - started
            self.assertEqual(control, {"status": "OK", "control": True})
            self.assertLess(elapsed, 1.5, "control request was serialized behind long polls")
        finally:
            release.set()
            for thread in poll_threads:
                thread.join(timeout=5.0)
            server.stop()
        self.assertEqual(len(poll_results), 2)


class FunnelTokenPermissionTest(unittest.TestCase):
    """``funnel.token`` is the loopback transport's shared auth secret for a corpus funnel.

    ``vector_store._send`` reads it and hands it to ``send_request``, and the TCP fallback has no
    peer-uid counterpart to the UDS ``SO_PEERCRED`` check, so a umask-readable token is a real
    cross-user path to a shard. The mode must therefore be applied by ``os.open`` at creation —
    a create-then-``_harden_file`` sequence publishes readable bytes for the window in between.
    """

    def _record_open(self):
        """Return ``(recorded, patcher)``; while patched, every ``os.open`` records (path, flags, mode).

        ``Path.write_text`` opens through the C-level ``io`` layer and never calls ``os.open``, so
        an empty recording is itself the pre-fix signature rather than a silent pass.

        ``vector_funnel.os`` *is* the ``os`` module, so the patch is process-wide for its duration,
        and POSIX notices. ``os.supports_dir_fd`` is a frozenset of the exact function OBJECTS the
        platform accepts a ``dir_fd`` argument for, so a wrapper drops out of it by identity --
        whereupon ``workspace_path_io/binding_reads.py:110-113`` refuses the workspace binding with
        "required POSIX dir-fd path authority is unavailable" and ``run_funnel`` returns 2. Windows
        binds its roots through the Win32 branch and never consults that set, which is why the
        omission stayed invisible until the suite met a real kernel. The wrapper forwards
        ``**kwargs`` to the real ``os.open`` and therefore genuinely does support ``dir_fd``, so
        declaring it is restoring a capability the recording removed, not granting one it lacks.
        """
        recorded: list = []
        real_open = os.open

        def recording_open(path, flags, mode=0o777, **kwargs):
            recorded.append((path, flags, mode))
            return real_open(path, flags, mode, **kwargs)

        dir_fd_capable = frozenset(os.supports_dir_fd | {recording_open})

        @contextlib.contextmanager
        def patcher():
            with mock.patch.object(vector_funnel.os, "open", recording_open), \
                 mock.patch.object(os, "supports_dir_fd", dir_fd_capable):
                yield

        return recorded, patcher()

    def _only_open_of(self, recorded: list, path: Path) -> tuple[int, int]:
        matches = [
            entry for entry in recorded
            if isinstance(entry[0], (str, os.PathLike))
            and os.path.normcase(os.fspath(entry[0])) == os.path.normcase(str(path))
        ]
        self.assertEqual(len(matches), 1, f"expected exactly one os.open of {path}; recorded {recorded}")
        return matches[0][1], matches[0][2]

    def test_token_write_creates_the_file_with_an_owner_only_mode(self) -> None:
        with temp_test_root(prefix="funnel-token-create-") as root:
            token = guard_path(root / vector_funnel.TOKEN_NAME, test_root=root)
            for case, leftover in (("fresh", None), ("stale", "world-readable leftover")):
                with self.subTest(case=case):
                    if leftover is not None:
                        token.write_text(leftover, encoding="utf-8")
                    recorded, patcher = self._record_open()
                    with patcher:
                        vector_funnel._write_owner_only(token, f"secret-{case}")
                    flags, mode = self._only_open_of(recorded, token)
                    self.assertEqual(mode, 0o600, "the token must be created owner-only, not hardened after")
                    self.assertTrue(flags & os.O_CREAT, f"token flags lack O_CREAT: {flags:#o}")
                    # O_EXCL is what makes the mode load-bearing: os.open applies it only when it
                    # creates the file, so an exclusive create is the only way a stale token cannot
                    # donate its own umask-derived mode to the new one.
                    self.assertTrue(flags & os.O_EXCL, f"token flags lack O_EXCL: {flags:#o}")
                    self.assertTrue(flags & os.O_WRONLY, f"token flags lack O_WRONLY: {flags:#o}")
                    self.assertEqual(token.read_text(encoding="utf-8"), f"secret-{case}")

    @unittest.skipIf(os.name != "posix", "POSIX file mode bits")
    def test_token_file_mode_is_owner_only_on_posix(self) -> None:
        with temp_test_root(prefix="funnel-token-posix-") as root:
            token = guard_path(root / vector_funnel.TOKEN_NAME, test_root=root)
            previous = os.umask(0)
            try:
                vector_funnel._write_owner_only(token, "fresh")
                self.assertEqual(stat.S_IMODE(os.stat(token).st_mode), 0o600,
                                 "a permissive umask must not widen the token")
                os.chmod(token, 0o666)
                vector_funnel._write_owner_only(token, "replacement")
                self.assertEqual(stat.S_IMODE(os.stat(token).st_mode), 0o600,
                                 "a stale world-readable token must not survive republication")
                self.assertEqual(token.read_text(encoding="utf-8"), "replacement")
            finally:
                os.umask(previous)

    def test_run_funnel_publishes_the_token_owner_only(self) -> None:
        """The publish site, not just the helper: the token the server is handed is on disk owner-only.

        Everything the daemon body would open for real is replaced — the service (which opens the
        shard), the loopback server (which binds an endpoint), and the registry (which reads the
        control database). The stub service reports an already-set stop event, so the serve loop
        exits on its first predicate and the run stays bounded.
        """
        from kaizen_components import vector_registry

        with temp_test_root(prefix="funnel-token-publish-") as root:
            runtime = guard_path(root / "runtime", test_root=root)
            runtime.mkdir()
            shard = guard_path(root / "evidence.db", test_root=root)
            token_file = runtime / vector_funnel.TOKEN_NAME
            seen: dict = {}

            class _Service:
                def __init__(self, *_args) -> None:
                    self.corpus_id = "evidence"
                    self.corpus_type = "evidence"
                    self.nonce = "stub-nonce"
                    self.stop_event = threading.Event()
                    self.stop_event.set()
                    self.last_op = time.monotonic()

                def handle(self, request):
                    return request

                def close(self) -> None:
                    pass

            class _Server:
                transport = "pipe"

                def __init__(self, _shard, runtime_dir, token, _handler) -> None:
                    published = runtime_dir / vector_funnel.TOKEN_NAME
                    seen["mode"] = stat.S_IMODE(os.stat(published).st_mode)
                    seen["on_disk"] = published.read_text(encoding="utf-8")
                    seen["handed_over"] = token

                def start(self) -> None:
                    pass

                def stop(self) -> None:
                    pass

            recorded, patcher = self._record_open()
            with patcher, \
                 mock.patch.object(vector_funnel, "FunnelService", _Service), \
                 mock.patch.object(loopback, "LoopbackServer", _Server), \
                 mock.patch.object(vector_registry, "corpus_row",
                                   return_value={"corpus_type": "evidence"}), \
                 mock.patch.object(vector_registry, "funnel_runtime_dir", return_value=runtime), \
                 mock.patch.object(vector_registry, "shard_file", return_value=shard), \
                 mock.patch.object(vector_registry, "record_funnel", return_value=None):
                self.assertEqual(vector_funnel.run_funnel("evidence"), 0)

            flags, mode = self._only_open_of(recorded, token_file)
            self.assertEqual(mode, 0o600, "run_funnel must publish the token owner-only")
            self.assertTrue(flags & os.O_EXCL, f"published token flags lack O_EXCL: {flags:#o}")
            self.assertEqual(seen["on_disk"], seen["handed_over"],
                             "the file the client reads must hold the token the server authenticates")
            if os.name == "posix":
                self.assertEqual(seen["mode"], 0o600)
            self.assertFalse(token_file.exists(), "the funnel must remove its token on teardown")


class _FunnelRunHarness(unittest.TestCase):
    """Shared stubs that let ``run_funnel`` execute without a control database or a real shard."""

    def _stubs(self, runtime: Path, shard: Path, seen: dict):
        """Return the patcher list for one bounded ``run_funnel`` call.

        The service stub reports an already-set stop event so the serve loop exits on its first
        predicate; the server stub records the identity file exactly as it stands while the funnel
        is live, which is the only moment the published identity can be observed.
        """
        from kaizen_components import vector_registry

        outer = self

        class _Service:
            def __init__(self, corpus_id, corpus_type, _shard) -> None:
                self.corpus_id = corpus_id
                self.corpus_type = corpus_type
                self.nonce = "service-nonce-0123456789abcdef"
                self.stop_event = threading.Event()
                self.stop_event.set()
                self.last_op = time.monotonic()
                seen["constructed"] = seen.get("constructed", 0) + 1

            def handle(self, request):
                return request

            def close(self) -> None:
                pass

        class _Server:
            transport = "pipe"

            def __init__(self, _shard, runtime_dir, token, _handler) -> None:
                self._runtime_dir = runtime_dir
                seen["token"] = token

            def start(self) -> None:
                pass

            def stop(self) -> None:
                identity = self._runtime_dir / vector_funnel.PIDFILE_NAME
                seen["identity_while_live"] = (
                    json.loads(identity.read_text(encoding="utf-8")) if identity.is_file() else None
                )
                outer.assertTrue(identity.is_file(), "the identity file must exist while the funnel serves")

        return [
            mock.patch.object(vector_funnel, "FunnelService", _Service),
            mock.patch.object(loopback, "LoopbackServer", _Server),
            mock.patch.object(vector_registry, "corpus_row", return_value={"corpus_type": "evidence"}),
            mock.patch.object(vector_registry, "funnel_runtime_dir", return_value=runtime),
            mock.patch.object(vector_registry, "shard_file", return_value=shard),
            mock.patch.object(vector_registry, "record_funnel", return_value=None),
        ]

    def _run(self, runtime: Path, shard: Path, seen: dict) -> int:
        with contextlib.ExitStack() as stack:
            for patcher in self._stubs(runtime, shard, seen):
                stack.enter_context(patcher)
            return vector_funnel.run_funnel("evidence")


class FunnelLifetimeLockTest(_FunnelRunHarness):
    """A funnel owns its corpus by holding one OS lock for its whole life (CODEX V-01, CLAUDE F-13).

    The pre-fix guard read a pidfile and asked whether that pid was alive. Two things follow from
    that and neither is acceptable: the read and the publish are separated by the shard open, so two
    concurrent starts can both pass; and a pid that the OS recycled to an unrelated process reads as
    a live funnel forever, so the corpus can never be opened again. An OS lock has neither property
    — it is atomic, and the kernel releases it when its holder dies.
    """

    def test_a_second_opener_loses_at_the_lock_before_the_shard_is_opened(self) -> None:
        from kaizen_components.orchestration.workspace_path_authority import WorkspacePathAuthority

        with temp_test_root(prefix="funnel-lock-second-") as root:
            runtime = guard_path(root / "runtime", test_root=root)
            runtime.mkdir()
            shard = guard_path(root / "evidence.db", test_root=root)
            with WorkspacePathAuthority(runtime) as holder:
                held = holder.acquire_process_lock(vector_funnel.LOCKFILE_NAME)
                try:
                    # The incumbent's published identity is what the loser reports; it is evidence, not authority.
                    (runtime / vector_funnel.PIDFILE_NAME).write_text(
                        json.dumps({"format": vector_funnel.FUNNEL_PROTOCOL, "corpus_id": "evidence",
                                    "pid": os.getpid(), "nonce": "incumbent-nonce"}),
                        encoding="utf-8",
                    )
                    seen: dict = {}
                    buffer = io.StringIO()
                    with contextlib.redirect_stderr(buffer):
                        code = self._run(runtime, shard, seen)
                    self.assertEqual(code, 2, "a second opener must be refused")
                    denial = json.loads(buffer.getvalue().strip().splitlines()[-1])
                    self.assertEqual(denial["code"], "DENIED_VECTOR_FUNNEL_LIVE", denial)
                    self.assertEqual(
                        denial["nonce"], "incumbent-nonce", "the denial names the incumbent it lost to",
                    )
                    self.assertNotIn(
                        "constructed", seen,
                        "the loser must not open the shard: the lock is claimed before the corpus row",
                    )
                finally:
                    held.close()

    def test_a_stale_identity_naming_a_live_pid_no_longer_blocks_a_successor(self) -> None:
        """PID reuse: the recorded pid is alive but belongs to some unrelated process.

        This test's own interpreter supplies that pid, so it is alive by construction and is
        provably not a funnel. Before the fix ``_pidfile_live`` returned it and the funnel refused
        to start for as long as the file survived.
        """
        with temp_test_root(prefix="funnel-lock-stale-") as root:
            runtime = guard_path(root / "runtime", test_root=root)
            runtime.mkdir()
            shard = guard_path(root / "evidence.db", test_root=root)
            (runtime / vector_funnel.PIDFILE_NAME).write_text(
                json.dumps({"pid": os.getpid(), "corpus_id": "evidence", "nonce": "dead-owner"}),
                encoding="utf-8",
            )
            seen: dict = {}
            self.assertEqual(self._run(runtime, shard, seen), 0,
                             "an unlocked stale identity must not block a successor")
            self.assertEqual(seen.get("constructed"), 1, "the successor opens the shard exactly once")
            self.assertNotEqual(seen["identity_while_live"]["nonce"], "dead-owner",
                                "the successor republishes its own identity over the stale one")

    def test_the_lifetime_lock_is_released_only_after_cleanup(self) -> None:
        from kaizen_components.orchestration.workspace_path_authority import WorkspacePathAuthority

        with temp_test_root(prefix="funnel-lock-release-") as root:
            runtime = guard_path(root / "runtime", test_root=root)
            runtime.mkdir()
            shard = guard_path(root / "evidence.db", test_root=root)
            seen: dict = {}
            self.assertEqual(self._run(runtime, shard, seen), 0)
            self.assertFalse((runtime / vector_funnel.PIDFILE_NAME).exists(),
                             "cleanup removes the identity file")
            self.assertFalse((runtime / vector_funnel.TOKEN_NAME).exists(),
                             "cleanup removes the token")
            with WorkspacePathAuthority(runtime) as successor:
                reclaimed = successor.acquire_process_lock(vector_funnel.LOCKFILE_NAME)
                reclaimed.close()


class FunnelAuthenticatedIdentityTest(_FunnelRunHarness):
    """The identity a funnel publishes and the identity it answers with must be the same funnel.

    ``ping`` used to return ``{corpus_id, corpus_type, pid, idle_seconds}`` and the pidfile used to
    carry a nonce that no reader anywhere in the tree consumed, so no client could tell the funnel
    it meant from any other process answering on that endpoint.
    """

    def _service(self, nonce: str = "nonce-abc", corpus_id: str = "evidence"):
        """A FunnelService with no shard behind it: ``ping`` must not depend on the connection."""
        service = vector_funnel.FunnelService.__new__(vector_funnel.FunnelService)
        service.corpus_id = corpus_id
        service.corpus_type = "evidence"
        service.nonce = nonce
        service.last_op = time.monotonic()
        return service

    def test_ping_binds_protocol_corpus_pid_and_nonce(self) -> None:
        service = self._service()
        reply = service.handle({"op": "ping"})
        self.assertEqual(reply["status"], "OK")
        self.assertEqual(reply["protocol"], vector_funnel.FUNNEL_PROTOCOL)
        self.assertEqual(reply["corpus_id"], "evidence")
        self.assertEqual(reply["pid"], os.getpid())
        self.assertEqual(reply["nonce"], "nonce-abc", "ping must bind THIS funnel's nonce")

    def test_published_identity_carries_every_authenticated_field(self) -> None:
        with temp_test_root(prefix="funnel-identity-publish-") as root:
            runtime = guard_path(root / "runtime", test_root=root)
            runtime.mkdir()
            shard = guard_path(root / "evidence.db", test_root=root)
            seen: dict = {}
            self.assertEqual(self._run(runtime, shard, seen), 0)
            identity = seen["identity_while_live"]
            self.assertEqual(identity["format"], vector_funnel.FUNNEL_PROTOCOL)
            self.assertEqual(identity["corpus_id"], "evidence")
            self.assertEqual(identity["corpus_type"], "evidence")
            self.assertEqual(identity["pid"], os.getpid())
            self.assertEqual(identity["nonce"], "service-nonce-0123456789abcdef")
            self.assertEqual(identity["endpoint"], "pipe")
            self.assertTrue(identity["started_at"])
            self.assertEqual(
                identity["token_sha256"],
                hashlib.sha256(seen["token"].encode("utf-8")).hexdigest(),
                "the identity file fingerprints the token the server authenticates with",
            )

    def test_identity_agreement_refuses_every_mismatched_field(self) -> None:
        identity = {
            "format": vector_funnel.FUNNEL_PROTOCOL, "corpus_id": "evidence", "pid": 4242,
            "nonce": "n1", "token_sha256": hashlib.sha256(b"tok").hexdigest(),
        }
        reply = {"status": "OK", "protocol": vector_funnel.FUNNEL_PROTOCOL,
                 "corpus_id": "evidence", "pid": 4242, "nonce": "n1"}
        self.assertTrue(vector_funnel.identity_agrees(identity, reply, "evidence", token="tok"))
        for label, mutation in (
            ("wrong nonce", {"nonce": "n2"}),
            ("wrong pid", {"pid": 4243}),
            ("wrong corpus", {"corpus_id": "code-vectors"}),
            ("wrong protocol", {"protocol": vector_funnel.FUNNEL_PROTOCOL + 1}),
            ("not OK", {"status": "DENIED"}),
            ("absent nonce", {"nonce": None}),
        ):
            with self.subTest(case=label):
                self.assertFalse(
                    vector_funnel.identity_agrees(identity, {**reply, **mutation}, "evidence", token="tok"),
                    f"{label} must not authenticate",
                )
        self.assertFalse(vector_funnel.identity_agrees(identity, reply, "code-vectors", token="tok"),
                         "the corpus the CALLER asked for must match too")
        self.assertFalse(vector_funnel.identity_agrees(identity, reply, "evidence", token="other"),
                         "a token that does not match the recorded fingerprint must not authenticate")

    def test_read_identity_refuses_an_absent_malformed_or_foreign_format_file(self) -> None:
        with temp_test_root(prefix="funnel-identity-read-") as root:
            runtime = guard_path(root / "runtime", test_root=root)
            runtime.mkdir()
            self.assertIsNone(vector_funnel.read_identity(runtime), "absent identity is not an identity")
            target = runtime / vector_funnel.PIDFILE_NAME
            target.write_text("{not json", encoding="utf-8")
            self.assertIsNone(vector_funnel.read_identity(runtime))
            target.write_text(json.dumps({"pid": 1}), encoding="utf-8")
            self.assertIsNone(vector_funnel.read_identity(runtime), "a pre-format file is not an identity")
            target.write_text(
                json.dumps({"format": vector_funnel.FUNNEL_PROTOCOL + 1, "pid": 1}), encoding="utf-8")
            self.assertIsNone(vector_funnel.read_identity(runtime), "a future format is not readable here")

    def test_cleanup_removes_only_an_identity_file_this_funnel_still_owns(self) -> None:
        """A third party rewrote the identity file while the funnel served; teardown leaves it alone."""
        from kaizen_components import vector_registry

        with temp_test_root(prefix="funnel-identity-cleanup-") as root:
            runtime = guard_path(root / "runtime", test_root=root)
            runtime.mkdir()
            shard = guard_path(root / "evidence.db", test_root=root)

            class _Service:
                def __init__(self, corpus_id, corpus_type, _shard) -> None:
                    self.corpus_id, self.corpus_type = corpus_id, corpus_type
                    self.nonce = "mine"
                    self.stop_event = threading.Event()
                    self.stop_event.set()
                    self.last_op = time.monotonic()

                def handle(self, request):
                    return request

                def close(self) -> None:
                    pass

            class _Server:
                transport = "pipe"

                def __init__(self, _shard, runtime_dir, token, _handler) -> None:
                    self._runtime_dir = runtime_dir

                def start(self) -> None:
                    pass

                def stop(self) -> None:
                    (self._runtime_dir / vector_funnel.PIDFILE_NAME).write_text(
                        json.dumps({"format": vector_funnel.FUNNEL_PROTOCOL, "pid": 1, "nonce": "theirs"}),
                        encoding="utf-8",
                    )

            with contextlib.ExitStack() as stack:
                for patcher in (
                    mock.patch.object(vector_funnel, "FunnelService", _Service),
                    mock.patch.object(loopback, "LoopbackServer", _Server),
                    mock.patch.object(vector_registry, "corpus_row", return_value={"corpus_type": "evidence"}),
                    mock.patch.object(vector_registry, "funnel_runtime_dir", return_value=runtime),
                    mock.patch.object(vector_registry, "shard_file", return_value=shard),
                    mock.patch.object(vector_registry, "record_funnel", return_value=None),
                ):
                    stack.enter_context(patcher)
                self.assertEqual(vector_funnel.run_funnel("evidence"), 0)
            surviving = json.loads((runtime / vector_funnel.PIDFILE_NAME).read_text(encoding="utf-8"))
            self.assertEqual(surviving["nonce"], "theirs",
                             "cleanup must not remove an identity file it no longer owns")

    def test_funnel_is_live_requires_identity_agreement_not_a_bare_ok(self) -> None:
        from kaizen_components import vector_store

        with temp_test_root(prefix="funnel-live-") as root:
            runtime = guard_path(root / "runtime", test_root=root)
            runtime.mkdir()
            (runtime / vector_funnel.TOKEN_NAME).write_text("tok", encoding="utf-8")
            (runtime / vector_funnel.PIDFILE_NAME).write_text(
                json.dumps({"format": vector_funnel.FUNNEL_PROTOCOL, "corpus_id": "evidence",
                            "corpus_type": "evidence", "pid": 4242, "nonce": "n1",
                            "token_sha256": hashlib.sha256(b"tok").hexdigest(),
                            "endpoint": "pipe", "started_at": "2026-07-30T00:00:00Z"}),
                encoding="utf-8",
            )
            from kaizen_components import vector_registry

            agreeing = {"status": "OK", "protocol": vector_funnel.FUNNEL_PROTOCOL,
                        "corpus_id": "evidence", "pid": 4242, "nonce": "n1"}
            cases = (
                ("agreeing", agreeing, True),
                # Same protocol, contradicting identity: the file does not describe the process
                # holding the shard, so the corpus's PUBLISHED owner is not live.
                ("successor with a fresh nonce", {**agreeing, "nonce": "n2", "pid": 99}, False),
                ("stale identity outlived its owner", {**agreeing, "pid": 99}, False),
                # Fail-safe fallback: a funnel from before this protocol still holds the shard open,
                # and every caller acts destructively on False.
                ("pre-protocol funnel", {"status": "OK", "corpus_id": "evidence", "pid": 4242}, True),
                ("no answer", {"status": "DENIED", "code": "DENIED_LOOPBACK_AUTH"}, False),
            )
            for label, reply, expected in cases:
                with self.subTest(case=label), \
                     mock.patch.object(vector_registry, "funnel_runtime_dir", return_value=runtime), \
                     mock.patch.object(vector_store, "_send", return_value=reply):
                    self.assertEqual(vector_store.funnel_is_live("evidence"), expected, label)
            with mock.patch.object(vector_registry, "funnel_runtime_dir", return_value=runtime):
                (runtime / vector_funnel.PIDFILE_NAME).unlink()
                with mock.patch.object(vector_store, "_send", return_value=agreeing):
                    self.assertTrue(vector_store.funnel_is_live("evidence"),
                                    "an answering funnel with no published identity still holds the shard")
                with mock.patch.object(vector_store, "_send", side_effect=ConnectionError("no funnel")):
                    self.assertFalse(vector_store.funnel_is_live("evidence"))


class LegacyResetFunnelOwnershipTest(unittest.TestCase):
    """Q12 legacy reset is the funnel-identity CLEANUP client named by CLAUDE F-13.

    It waited for a pid to die AND the identity file to vanish. Under PID reuse the first condition
    never becomes true, so the reset stayed permanently denied behind DENIED_Q12_LEGACY_FUNNEL_LIVE.
    The identity file is published and retired under the lifetime lock, so its absence is the
    owner's own cleanup proof and is the only condition the wait may depend on.
    """

    def test_wait_for_shutdown_returns_once_the_identity_file_is_gone_despite_a_reused_pid(self) -> None:
        from kaizen_components.code_vectors import legacy_reset

        with temp_test_root(prefix="legacy-reset-wait-") as root:
            runtime = guard_path(root / "runtime", test_root=root)
            runtime.mkdir()
            # os.getpid() is alive by construction and is provably not the legacy funnel.
            legacy_reset._wait_for_shutdown(runtime, os.getpid())

    def test_wait_for_shutdown_still_denies_while_the_identity_file_survives(self) -> None:
        from kaizen_components.code_vectors import legacy_reset
        from kaizen_components.denials import KaizenDenied

        with temp_test_root(prefix="legacy-reset-deny-") as root:
            runtime = guard_path(root / "runtime", test_root=root)
            runtime.mkdir()
            (runtime / "funnel.json").write_text("{}", encoding="utf-8")
            with mock.patch.object(legacy_reset.time, "monotonic", side_effect=[0.0, 1.0, 99.0]), \
                 self.assertRaises(KaizenDenied) as denied:
                legacy_reset._wait_for_shutdown(runtime, None)
            self.assertEqual(denied.exception.code, "DENIED_Q12_LEGACY_FUNNEL_LIVE")

    def test_inspection_calls_a_funnel_live_only_when_an_identity_is_published(self) -> None:
        from kaizen_components.code_vectors import legacy_reset

        with temp_test_root(prefix="legacy-reset-live-") as root:
            runtime = guard_path(root / "runtime", test_root=root)
            runtime.mkdir()
            self.assertFalse(legacy_reset._funnel_live(runtime, os.getpid()),
                             "a live pid with no published identity is not a live funnel")
            (runtime / "funnel.json").write_text(
                json.dumps({"pid": os.getpid()}), encoding="utf-8")
            self.assertTrue(legacy_reset._funnel_live(runtime, os.getpid()))
            self.assertFalse(legacy_reset._funnel_live(runtime, None))


if __name__ == "__main__":
    unittest.main()
