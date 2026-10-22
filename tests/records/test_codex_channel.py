"""A Codex adapter that never opened has no app-server channel, so every request refuses with the open it needs."""
from __future__ import annotations

import unittest

from kaizen_components.orchestration.adapters.codex import CodexAdapter
from kaizen_components.orchestration.adapters.codex_support import DENIED_ENGINE_UNAVAILABLE, CodexAdapterError
from kaizen_components.orchestration.policy import PolicyEngine


class UnopenedChannelChecks(unittest.TestCase):
    def setUp(self):
        self.adapter = CodexAdapter(PolicyEngine(protected_paths=[], rules=[]))

    def refused(self, call):
        with self.assertRaises(CodexAdapterError) as caught:
            call()
        self.assertEqual(caught.exception.code, DENIED_ENGINE_UNAVAILABLE)
        self.assertTrue(caught.exception.fields["required_action"])

    def test_starting_a_thread_refuses_before_the_adapter_opened(self):
        self.refused(lambda: self.adapter.start_thread(cwd="."))

    def test_starting_a_turn_refuses_before_the_adapter_opened(self):
        self.adapter.thread_id = "thread"
        self.refused(lambda: self.adapter.start_turn("prompt"))

    def test_resuming_a_thread_refuses_before_the_adapter_opened(self):
        self.refused(lambda: self.adapter.resume("thread"))


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": ["kaizen_components.orchestration.adapters.codex_runtime.sandbox",
                 "kaizen_components.orchestration.adapters.codex_runtime.turns",
                 "kaizen_components.orchestration.adapters.codex_runtime.execution"],
}


if __name__ == "__main__":
    unittest.main()
