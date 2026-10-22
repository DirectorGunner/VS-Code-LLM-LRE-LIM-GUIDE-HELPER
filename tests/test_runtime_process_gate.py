"""Exact-process discovery, no-network failure states, and platform observation contracts."""

from __future__ import annotations

import json
import os
import ctypes
import socket
import io
import shutil
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from kaizen_components import llama_cpp_availability as gate
from kaizen_components import local_listener_observation as listeners
from kaizen_components import local_process_observation as processes
from kaizen_components import model_availability, paths
from kaizen_components import runtime_availability_bridge as bridge
from kaizen_components.orchestration.supervision.local_platform_probe import SupervisorLocalPlatformProbePart


class RuntimeGateChecks(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="runtime-gate-", dir=paths.WORK_ROOT))
        self.addCleanup(shutil.rmtree, self.root)
        self.profile = self.root / "llama.cpp/active.json"
        self.profile.parent.mkdir()
        self.executable = self.profile.parent / "llama-server.exe"
        self.executable.write_bytes(b"test executable")
        self.profile.write_text(json.dumps({
            "schema_version": 1, "selection_id": "test", "runtime": "llama.cpp", "active": True,
            "executable": str(self.executable), "base_url": "http://127.0.0.1:8080/v1",
            "sha256": "0" * 64,
        }))
        self.identity = processes.ProcessIdentity(123, 456, processes.canonical(self.executable))
        self.process = self.patch(processes, "selected_processes", return_value=(self.identity,))
        self.capture = self.patch(processes, "capture", return_value=self.identity)
        self.listener = self.patch(listeners, "listener_pids", return_value=frozenset({123}))
        self.http = self.patch(model_availability, "request_json", return_value={"data": [{"id": "model"}]})

    def patch(self, target, name, **kwargs):
        patcher = mock.patch.object(target, name, **kwargs)
        result = patcher.start()
        self.addCleanup(patcher.stop)
        return result

    def failed(self, state):
        with self.assertRaises(gate.RuntimeUnavailable) as caught:
            model_availability.llama_cpp_models(self.root)
        self.assertEqual(caught.exception.state, state)
        self.http.assert_not_called()

    def test_stopped_skips_listener_and_http(self):
        self.process.return_value = ()
        self.failed("stopped")
        self.listener.assert_not_called()

    def test_unreadable_process_skips_listener_and_http(self):
        self.process.side_effect = PermissionError("process denied")
        self.failed("unknown")
        self.listener.assert_not_called()

    def test_pid_reuse_before_listener_skips_listener_and_http(self):
        self.capture.return_value = processes.ProcessIdentity(123, 789, self.identity.executable)
        self.failed("unknown")
        self.listener.assert_not_called()

    def test_process_exit_before_listener_skips_listener_and_http(self):
        self.capture.return_value = None
        self.failed("unknown")
        self.listener.assert_not_called()

    def test_absent_or_wrong_owner_listener_skips_http(self):
        for owners in (frozenset(), frozenset({999})):
            with self.subTest(owners=owners):
                self.listener.return_value = owners
                self.failed("not_ready")

    def test_listener_inspection_unknown_skips_http(self):
        self.listener.side_effect = PermissionError("table denied")
        self.failed("unknown")

    def test_ready_queries_models_and_rechecks_identity(self):
        self.assertEqual(model_availability.llama_cpp_models(self.root),
                         ("http://127.0.0.1:8080/v1", frozenset({"model"})))
        self.assertGreaterEqual(self.capture.call_count, 3)
        self.http.assert_called_once()

    def test_process_reuse_after_http_discards_catalog(self):
        self.capture.side_effect = [self.identity, self.identity, None]
        with self.assertRaises(gate.RuntimeUnavailable) as caught:
            model_availability.llama_cpp_models(self.root)
        self.assertEqual(caught.exception.state, "unknown")
        self.http.assert_called_once()

    def test_profile_change_during_http_discards_catalog(self):
        def change(*args, **kwargs):
            value = json.loads(self.profile.read_text())
            value["selection_id"] = "different"
            self.profile.write_text(json.dumps(value))
            return {"data": [{"id": "model"}]}

        self.http.side_effect = change
        with self.assertRaises(gate.RuntimeUnavailable) as caught:
            model_availability.llama_cpp_models(self.root)
        self.assertEqual(caught.exception.state, "unknown")

    def test_profile_endpoint_mismatch_skips_all_observation(self):
        with self.assertRaises(gate.RuntimeUnavailable):
            gate.require_running(self.root, base_url="http://127.0.0.1:9999/v1")
        self.process.assert_not_called()
        self.listener.assert_not_called()
        self.http.assert_not_called()

    def test_malformed_profile_skips_all_observation(self):
        self.profile.write_text("{}")
        self.failed("unknown")
        self.process.assert_not_called()
        self.listener.assert_not_called()

    def test_running_without_catalog_is_not_ready(self):
        self.http.side_effect = ConnectionRefusedError("refused")
        with self.assertRaises(gate.RuntimeUnavailable) as caught:
            model_availability.llama_cpp_models(self.root)
        self.assertEqual(caught.exception.state, "not_ready")

    def test_localhost_http_is_pinned_to_verified_numeric_listener(self):
        profile = json.loads(self.profile.read_text())
        profile["base_url"] = "http://localhost:8080/v1"
        self.profile.write_text(json.dumps(profile))
        self.listener.side_effect = lambda host, port, candidates: frozenset({123}) if host == "::1" else frozenset()
        base, models = model_availability.llama_cpp_models(self.root)
        self.assertEqual(base, "http://[::1]:8080/v1")
        self.assertEqual(self.http.call_args.args[0], "http://[::1]:8080/v1/models")
        self.assertNotIn("localhost", [call.args[0] for call in self.listener.call_args_list])

    def test_supervisor_uses_numeric_url_and_no_proxy_or_redirect(self):
        binding = SimpleNamespace(platform_id="openai_compatible", base_url="http://localhost:8080/v1", api_key=None)
        profile = json.loads(self.profile.read_text())
        profile["base_url"] = binding.base_url
        self.profile.write_text(json.dumps(profile))
        response = mock.MagicMock()
        response.__enter__.return_value.read.return_value = b'{"data":[{"id":"model"}]}'
        with mock.patch("kaizen_components.orchestration.local_runtime_pointer.resolve_devroot", return_value=self.root), \
                mock.patch("urllib.request.build_opener") as build:
            build.return_value.open.return_value = response
            result = SupervisorLocalPlatformProbePart()._probe_local_platform_models_once(binding)
        handlers = build.call_args.args
        self.assertEqual(handlers[0].proxies, {})
        self.assertEqual(build.return_value.open.call_args.args[0].full_url, "http://127.0.0.1:8080/v1/models")
        with self.assertRaisesRegex(ValueError, "must not redirect"):
            handlers[1].redirect_request(None, None, 302, "redirect", {}, "http://127.0.0.1:8080/elsewhere")
        self.assertEqual(result[0]["id"], "model")

    def test_supervisor_stopped_checks_no_catalog_or_memo(self):
        binding = SimpleNamespace(platform_id="openai_compatible", base_url="http://127.0.0.1:8080/v1")
        with mock.patch("kaizen_components.orchestration.local_runtime_pointer.resolve_devroot", return_value=self.root):
            self.process.return_value = ()
            subject = SupervisorLocalPlatformProbePart()
            with mock.patch("urllib.request.build_opener") as opener:
                with self.assertRaises(gate.RuntimeUnavailable) as caught:
                    subject._probe_local_platform_models(binding)
                self.assertEqual(caught.exception.state, "stopped")
                opener.assert_not_called()
                self.listener.assert_not_called()

    def test_an_interrupted_probe_memoizes_nothing_and_frees_its_slot(self):
        subject = SupervisorLocalPlatformProbePart()
        subject._local_catalog_probe_lock = threading.Lock()
        subject._local_catalog_probe_memo = {}
        subject._local_catalog_probe_inflight = {}
        subject._capability_publish_seq = 1
        subject._capabilities_refresh_event = threading.Event()
        binding = SimpleNamespace(endpoint_config_hash="endpoint")
        with mock.patch.object(subject, "_llama_cpp_process_gate", return_value=None), \
                mock.patch.object(subject, "_probe_local_platform_models_bounded", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                subject._probe_local_platform_models(binding)
        self.assertEqual(subject._local_catalog_probe_memo, {})
        self.assertEqual(subject._local_catalog_probe_inflight, {})

    def test_bridge_distinguishes_stopped_unknown_ready_and_model_missing(self):
        request = {"selection_id": "test", "base_url": "http://127.0.0.1:8080/v1", "executable_sha256": "0" * 64}
        with mock.patch.object(bridge, "resolve_devroot", return_value=self.root):
            self.process.return_value = ()
            self.assertEqual(bridge.availability(request)["state"], "stopped")
            self.listener.assert_not_called()
            self.http.assert_not_called()
            self.process.side_effect = PermissionError("denied")
            self.assertEqual(bridge.availability(request)["state"], "unknown")
            self.listener.assert_not_called()
            self.http.assert_not_called()
            self.process.side_effect = None
            self.process.return_value = (self.identity,)
            self.assertEqual(bridge.availability(request)["state"], "ready")
            self.assertEqual(bridge.availability({**request, "model_id": "absent"})["state"], "model_missing")

    def test_bridge_changed_profile_never_observes_process_or_network(self):
        request = {"selection_id": "other", "base_url": "http://127.0.0.1:8080/v1", "executable_sha256": "0" * 64}
        with mock.patch.object(bridge, "resolve_devroot", return_value=self.root):
            self.assertEqual(bridge.availability(request)["state"], "unknown")
        self.process.assert_not_called()
        self.listener.assert_not_called()
        self.http.assert_not_called()

    def test_bridge_stdin_returns_structured_stopped_without_denial(self):
        request = {"selection_id": "test", "base_url": "http://127.0.0.1:8080/v1", "executable_sha256": "0" * 64}
        self.process.return_value = ()
        with mock.patch.object(bridge, "resolve_devroot", return_value=self.root), \
                mock.patch.object(bridge.sys, "stdin", SimpleNamespace(buffer=io.BytesIO(json.dumps(request).encode()))), \
                mock.patch.object(bridge.sys, "stdout", new_callable=io.StringIO) as output:
            self.assertEqual(bridge.runtime_availability_main(["--output_json"]), 0)
        self.assertEqual(json.loads(output.getvalue())["state"], "stopped")
        self.listener.assert_not_called()
        self.http.assert_not_called()

    def test_bridge_invalid_and_oversized_stdin_have_typed_denial(self):
        for raw in (b"{}", b"x" * (bridge.MAX_REQUEST_BYTES + 1)):
            with self.subTest(size=len(raw)), \
                    mock.patch.object(bridge.sys, "stdin", SimpleNamespace(buffer=io.BytesIO(raw))), \
                    mock.patch.object(bridge.sys, "stderr", new_callable=io.StringIO) as output:
                self.assertEqual(bridge.runtime_availability_main(["--output_json"]), 2)
            response = json.loads(output.getvalue())
            self.assertEqual(response["code"], "DENIED_RUNTIME_AVAILABILITY_REQUEST")
            self.assertIn("required_action", response)
        self.process.assert_not_called()
        self.http.assert_not_called()


class ObservationChecks(unittest.TestCase):
    def test_linux_candidates_use_executable_even_when_comm_is_changed_or_nonascii(self):
        for name in ("llama-server", "模型执行文件名称很长"):
            with self.subTest(name=name):
                executable = Path("/selected") / name
                with mock.patch.object(Path, "iterdir", return_value=iter([Path("/proc/12")])), \
                        mock.patch.object(processes.os, "readlink", return_value=str(executable)), \
                        mock.patch.object(Path, "read_text", side_effect=AssertionError("comm must not decide identity")):
                    self.assertEqual(processes._linux_candidates(executable), ([12], False))

    def test_linux_unreadable_executable_cannot_establish_absence(self):
        with mock.patch.object(Path, "iterdir", return_value=iter([Path("/proc/12")])), \
                mock.patch.object(processes.os, "readlink", side_effect=PermissionError("denied")):
            self.assertEqual(processes._linux_candidates(Path("/selected/llama-server")), ([], True))

    def test_linux_mixed_permissions_preserve_exact_readable_match(self):
        executable = Path("/selected/llama-server")
        identity = processes.ProcessIdentity(13, 456, processes.canonical(executable))
        observed_os = mock.Mock(wraps=os)
        observed_os.name = "posix"
        observed_os.readlink.side_effect = [PermissionError("other process"), str(executable)]
        with mock.patch.object(processes, "os", observed_os), \
                mock.patch.object(processes.sys, "platform", "linux"), \
                mock.patch.object(Path, "iterdir", return_value=iter([Path("/proc/12"), Path("/proc/13")])), \
                mock.patch.object(processes, "capture", return_value=identity):
            self.assertEqual(processes.selected_processes(executable), (identity,))

    def test_linux_incomplete_enumeration_is_unknown_without_surviving_match(self):
        observed_os = mock.Mock(wraps=os)
        observed_os.name = "posix"
        for candidates in ([], [13]):
            with self.subTest(candidates=candidates), \
                    mock.patch.object(processes, "os", observed_os), \
                    mock.patch.object(processes.sys, "platform", "linux"), \
                    mock.patch.object(processes, "_linux_candidates", return_value=(candidates, True)), \
                    mock.patch.object(processes, "capture", return_value=None):
                with self.assertRaisesRegex(OSError, "absence is unknown"):
                    processes.selected_processes(Path("/selected/llama-server"))
    def test_linux_identity_checks_birth_executable_and_argv(self):
        stat = "12 (llama-server) S " + " ".join(["0"] * 18 + ["999"] + ["0"] * 2)
        observed_os = mock.Mock(wraps=os)
        observed_os.name = "posix"
        observed_os.readlink.return_value = "/selected/llama-server"
        with mock.patch.object(processes, "os", observed_os), \
                mock.patch.object(processes.sys, "platform", "linux"), \
                mock.patch.object(Path, "read_text", side_effect=[stat, stat]), \
                mock.patch.object(Path, "read_bytes", return_value=b"llama-server\0--port\08080") as argv:
            found = processes.capture(12)
        self.assertEqual((found.pid, found.born), (12, 999))
        argv.assert_called_once()

    def test_linux_listener_decodes_addresses_and_owner_inode(self):
        table = "header\n0: 0100007F:1F90 00000000:0000 0A 0 0 0 0 0 42\n"
        with mock.patch.object(Path, "read_text", side_effect=[table, "header\n"]):
            self.assertEqual(listeners._linux_rows(), [("127.0.0.1", 8080, "42")])
        observed_os = mock.Mock(wraps=os)
        observed_os.name = "posix"
        observed_os.readlink.return_value = "socket:[42]"
        with mock.patch.object(listeners, "os", observed_os), \
                mock.patch.object(listeners.sys, "platform", "linux"), \
                mock.patch.object(listeners, "_linux_rows", return_value=[("127.0.0.1", 8080, "42")]), \
                mock.patch.object(Path, "iterdir", return_value=iter([Path("/proc/12/fd/3")])):
            self.assertEqual(listeners.listener_pids("127.0.0.1", 8080, (12,)), frozenset({12}))

    def test_windows_native_listener_table_decodes_ipv4_and_ipv6(self):
        ipv4 = listeners._Tcp4()
        ipv4.state, ipv4.address = 2, int.from_bytes(socket.inet_pton(socket.AF_INET, "127.0.0.1"), "little")
        ipv4.port, ipv4.pid = socket.htons(8080), 12
        ipv6 = listeners._Tcp6()
        ipv6.address[:] = socket.inet_pton(socket.AF_INET6, "::1")
        ipv6.state, ipv6.port, ipv6.pid = 2, socket.htons(8081), 13
        tables = {family: (1).to_bytes(4, "little") + bytes(row)
                  for family, row in ((socket.AF_INET, ipv4), (socket.AF_INET6, ipv6))}

        def query(buffer, size, ordered, family, table, reserved):
            raw = tables[family]
            ctypes.cast(size, ctypes.POINTER(ctypes.c_uint32))[0] = len(raw)
            if buffer is None:
                return 122
            ctypes.memmove(buffer, raw, len(raw))
            return 0

        api = SimpleNamespace(GetExtendedTcpTable=mock.Mock(side_effect=query))
        with mock.patch.object(ctypes, "WinDLL", return_value=api, create=True):
            self.assertEqual(listeners._windows_listeners(), [("127.0.0.1", 8080, 12), ("::1", 8081, 13)])

    def test_wrong_executable_is_not_a_match(self):
        expected = Path("/selected/llama-server")
        other = processes.ProcessIdentity(1, 2, processes.canonical("/other/llama-server"))
        with mock.patch.object(processes.os, "name", "nt"), \
                mock.patch.object(processes, "_windows_candidates", return_value=[1]), \
                mock.patch.object(processes, "capture", return_value=other):
            self.assertEqual(processes.selected_processes(expected), ())

    def test_windows_capture_requests_query_only(self):
        captured = {"state": "ok", "pid": 1, "creation_time_100ns": 9, "image_path": "C:/test.exe"}
        with mock.patch.object(processes.os, "name", "nt"), \
                mock.patch.object(processes.process_identity, "capture_identity", return_value=captured) as read:
            result = processes.capture(1)
        read.assert_called_once_with(1, query_only=True)
        self.assertEqual((result.pid, result.born), (1, 9))

    def test_windows_listener_selects_exact_pid_address_and_port(self):
        rows = [("127.0.0.1", 8080, 4), ("::1", 8080, 5), ("0.0.0.0", 8081, 4)]
        with mock.patch.object(listeners.os, "name", "nt"), \
                mock.patch.object(listeners, "_windows_listeners", return_value=rows):
            self.assertEqual(listeners.listener_pids("127.0.0.1", 8080, (4,)), frozenset({4}))

    def test_windows_shared_endpoint_with_unverified_owner_is_unknown(self):
        rows = [("127.0.0.1", 8080, 4), ("0.0.0.0", 8080, 5)]
        with mock.patch.object(listeners.os, "name", "nt"), \
                mock.patch.object(listeners, "_windows_listeners", return_value=rows):
            with self.assertRaises(OSError):
                listeners.listener_pids("127.0.0.1", 8080, (4,))

    def test_address_matching_preserves_address_family(self):
        self.assertTrue(listeners._accepts("0.0.0.0", "127.0.0.1"))
        self.assertTrue(listeners._accepts("::", "::1"))
        self.assertFalse(listeners._accepts("::1", "127.0.0.1"))
        self.assertFalse(listeners._accepts("192.168.1.2", "127.0.0.1"))


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "subjects": ["kaizen_components.llama_cpp_availability",
    "kaizen_components.local_process_observation", "kaizen_components.local_listener_observation",
    "kaizen_components.runtime_availability_bridge",
    "kaizen_components.model_availability", "kaizen_components.orchestration.supervision.local_platform_probe"],
    "effect": "filesystem",
}


if __name__ == "__main__":
    unittest.main()
