"""The monitor's emergency stop ends only the GPU processes it listed, each proven through the handle that ends it."""
import os
from types import SimpleNamespace
import unittest
from unittest.mock import call, mock_open, patch

from kaizen_components import model_monitor as monitor, process_identity

LISTED = {"pid": 4242, "name": "python.exe", "created": 1337}


def identity(created=1337, image_path="C:\\Tools\\python.exe"):
    return {"state": "ok", "pid": 4242, "creation_time_100ns": created, "image_path": image_path}


class ListingIdentityChecks(unittest.TestCase):
    def test_the_listing_records_the_creation_time_of_a_process_still_under_its_name(self):
        smi = SimpleNamespace(returncode=0, stdout=(
            "4242, C:\\Tools\\python.exe, 512\n77, C:\\Windows\\explorer.exe, 10\n5150, C:\\Other\\ollama.exe, 900\n"))
        captured = {4242: identity(),
                    5150: {"state": "ok", "pid": 5150, "creation_time_100ns": 9, "image_path": "C:\\Other\\notepad.exe"}}
        with patch.object(monitor.subprocess, "run", return_value=smi), \
                patch.object(monitor, "gpu_per_process", return_value={}), \
                patch.object(monitor.process_identity, "windows", return_value=True), \
                patch.object(monitor.process_identity, "capture_identity",
                             side_effect=lambda pid, query_only: captured[pid]) as capture:
            listed = monitor.gpu_processes()
        self.assertEqual([p["pid"] for p in listed["procs"]], [4242, 5150])
        self.assertEqual(listed["procs"][0]["created"], 1337)
        self.assertNotIn("created", listed["procs"][1])  # the pid already names another executable
        self.assertTrue(all(call.kwargs == {"query_only": True} for call in capture.call_args_list))

    def test_the_linux_start_time_is_field_22_counted_after_the_last_parenthesis(self):
        stat = "4242 (py (x) thon) S" + " 1" * 18 + " 987654 0 0\n"
        with patch.object(monitor, "open", mock_open(read_data=stat.encode("ascii")), create=True) as opened:
            self.assertEqual(monitor._linux_start_ticks(4242), 987654)
        opened.assert_called_once_with("/proc/4242/stat", "rb")
        with patch.object(monitor, "open", side_effect=FileNotFoundError, create=True):
            self.assertIsNone(monitor._linux_start_ticks(4242))

    def test_a_linux_listing_carries_the_start_time(self):
        with patch.object(monitor.process_identity, "windows", return_value=False), \
                patch.object(monitor, "_linux", return_value=True), \
                patch.object(monitor, "_linux_start_ticks", return_value=987654):
            self.assertEqual(monitor._creation_stamp(4242, "python3"), 987654)


class EmergencyStopChecks(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(monitor, "ollama_loaded", return_value={"reachable": False}))
        self.enterContext(patch.object(monitor, "_linux", return_value=False))
        self.open = self.enterContext(patch.object(monitor.process_identity, "open_process",
                                                   return_value={"state": "ok", "handle": 7}))
        self.read = self.enterContext(patch.object(monitor.process_identity, "identity_from_handle",
                                                   return_value=identity()))
        self.end = self.enterContext(patch.object(monitor.process_identity, "terminate_handle",
                                                  return_value={"state": "ok"}))
        self.close = self.enterContext(patch.object(monitor.process_identity, "close_handle",
                                                    return_value={"state": "ok"}))

    def test_a_listed_process_is_terminated_through_the_handle_that_proved_it(self):
        result = monitor.stop_gpu_models([dict(LISTED)])
        self.assertEqual(result["processes_killed"], [{"pid": 4242, "name": "python.exe"}])
        self.assertEqual(result["processes_skipped"], [])
        self.open.assert_called_once_with(4242)
        self.read.assert_called_once_with(7, 4242)
        self.end.assert_called_once_with(7)
        self.close.assert_called_once_with(7)

    def test_a_reused_pid_is_skipped_and_never_terminated(self):
        for current in (identity(created=1338), identity(image_path="C:\\Other\\notepad.exe")):
            with self.subTest(current=current):
                self.read.return_value = current
                self.end.reset_mock()
                self.close.reset_mock()
                result = monitor.stop_gpu_models([dict(LISTED)])
                self.assertEqual(result["processes_killed"], [])
                self.assertEqual(result["processes_skipped"],
                                 [{"pid": 4242, "name": "python.exe", "reason": monitor.REASON_DIFFERENT_PROCESS}])
                self.end.assert_not_called()
                self.close.assert_called_once_with(7)

    def test_an_exited_or_unverified_process_is_skipped_untouched(self):
        self.open.return_value = {"state": "unavailable", "reason": process_identity.REASON_EXITED, "win32_error": 87}
        exited = monitor.stop_gpu_models([dict(LISTED)])
        self.assertEqual(exited["processes_skipped"][0]["reason"], process_identity.REASON_EXITED)
        unverified = monitor.stop_gpu_models([{"pid": 4242, "name": "python.exe"}])
        self.assertEqual(unverified["processes_skipped"][0]["reason"], monitor.REASON_UNVERIFIED)
        self.assertEqual(self.open.call_count, 1)  # the unverified process is never opened
        self.end.assert_not_called()
        self.close.assert_not_called()

    def test_the_monitor_never_stops_itself_and_unloads_every_resident_model(self):
        self.enterContext(patch.object(monitor, "ollama_loaded", return_value={
            "reachable": True, "endpoint": "http://127.0.0.1:11434", "loaded": [{"model": "fixture:7b"}]}))
        unload = self.enterContext(patch.object(monitor, "_ollama_unload"))
        result = monitor.stop_gpu_models([{**LISTED, "pid": os.getpid()}])
        self.assertEqual(result["ollama_unloaded"], ["fixture:7b"])
        unload.assert_called_once_with("http://127.0.0.1:11434", "fixture:7b")
        self.open.assert_not_called()
        self.assertEqual(result["total"], 1)


class LinuxStopChecks(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(monitor, "ollama_loaded", return_value={"reachable": False}))
        self.enterContext(patch.object(monitor, "_linux", return_value=True))
        self.enterContext(patch.object(monitor.signal, "SIGKILL", 9, create=True))
        self.pidfd_open = self.enterContext(patch.object(monitor.os, "pidfd_open", create=True, return_value=99))
        self.send = self.enterContext(patch.object(monitor.signal, "pidfd_send_signal", create=True))
        self.close = self.enterContext(patch.object(monitor.os, "close"))
        self.started = self.enterContext(patch.object(monitor, "_linux_start_ticks", return_value=1337))

    def test_a_listed_process_is_killed_through_the_pidfd_that_proved_it(self):
        result = monitor.stop_gpu_models([dict(LISTED)])
        self.assertEqual(result["processes_killed"], [{"pid": 4242, "name": "python.exe"}])
        self.pidfd_open.assert_called_once_with(4242)
        self.assertEqual(self.send.call_args_list, [call(99, 0), call(99, 9)])
        self.close.assert_called_once_with(99)

    def test_a_reused_pid_is_skipped_and_never_killed(self):
        self.started.return_value = 1338
        result = monitor.stop_gpu_models([dict(LISTED)])
        self.assertEqual(result["processes_skipped"],
                         [{"pid": 4242, "name": "python.exe", "reason": monitor.REASON_DIFFERENT_PROCESS}])
        self.assertEqual(self.send.call_args_list, [call(99, 0)])
        self.close.assert_called_once_with(99)

    def test_a_process_that_exits_before_or_during_the_check_is_skipped(self):
        self.pidfd_open.side_effect = ProcessLookupError
        before = monitor.stop_gpu_models([dict(LISTED)])
        self.assertEqual(before["processes_skipped"][0]["reason"], process_identity.REASON_EXITED)
        self.close.assert_not_called()
        self.pidfd_open.side_effect = None
        self.send.side_effect = ProcessLookupError  # gone after the /proc read, which may then describe a successor
        during = monitor.stop_gpu_models([dict(LISTED)])
        self.assertEqual(during["processes_skipped"][0]["reason"], process_identity.REASON_EXITED)
        self.assertEqual(self.send.call_args_list, [call(99, 0)])
        self.close.assert_called_once_with(99)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": ["kaizen_components.model_monitor"],
}
