"""Provider cleanup keeps drained output on the original interruption."""

import io
import subprocess
import unittest
from unittest.mock import Mock, patch

from kaizen_components.reprose_engine.runners import provider_process as process


class ProviderInterruptionTests(unittest.TestCase):
    def invoke(self, child):
        with patch.object(process, "spawn_provider", return_value=child):
            process.run_provider(["synthetic-provider"], cwd=".", env={},
                                 stdin=io.BytesIO(b"prompt"), timeout=1)

    def assert_streams(self, error):
        self.assertEqual(error.provider_stdout, b"complete output")
        self.assertEqual(error.provider_stderr, b"complete error")
        self.assertEqual(error.provider_return_code, 9)

    def test_communication_interrupt_keeps_identity_and_drained_streams(self):
        interruption = KeyboardInterrupt("stop")
        child = Mock(returncode=9)
        child.communicate.side_effect = interruption
        with patch.object(process, "cleanup_failed_child", return_value=(
            b"complete output", b"complete error", [], True, None,
        )) as cleanup, self.assertRaises(KeyboardInterrupt) as caught:
            self.invoke(child)
        self.assertIs(caught.exception, interruption)
        self.assert_streams(interruption)
        self.assertTrue(any("termination was proven" in note for note in interruption.__notes__))
        cleanup.assert_called_once()

    def test_timeout_cleanup_interrupt_keeps_drained_streams(self):
        interruption = SystemExit(130)
        child = Mock(returncode=9)
        child.communicate.side_effect = subprocess.TimeoutExpired("synthetic", 1)
        with patch.object(process, "cleanup_failed_child", return_value=(
            b"complete output", b"complete error", [], True, interruption,
        )), self.assertRaises(SystemExit) as caught:
            self.invoke(child)
        self.assertIs(caught.exception, interruption)
        self.assert_streams(interruption)

    def test_success_cleanup_interrupt_keeps_completed_streams(self):
        interruption = KeyboardInterrupt("cleanup stop")
        child = Mock(returncode=9)
        child.communicate.return_value = (b"complete output", b"complete error")
        with patch.object(process, "shutdown_completed_child", side_effect=interruption), \
                self.assertRaises(KeyboardInterrupt) as caught:
            self.invoke(child)
        self.assertIs(caught.exception, interruption)
        self.assert_streams(interruption)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": ["kaizen_components.reprose_engine.runners.provider_process"],
}


if __name__ == "__main__":
    unittest.main()
