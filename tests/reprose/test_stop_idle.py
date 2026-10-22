"""Accept only the native idle sentinel without relaxing process-table validity."""

import unittest

from kaizen_components.reprose_engine.controllers.stop_control import _validated_table


class StopIdleTests(unittest.TestCase):
    def test_native_idle_is_not_a_target_and_positive_rows_are_unchanged(self):
        source = {0: (0, "[System Process]"), 412: (4, "python.exe"), 900: (412, "codex.exe")}
        before = dict(source)
        self.assertEqual(_validated_table(lambda: source),
                         {412: (4, "python.exe"), 900: (412, "codex.exe")})
        self.assertEqual(source, before)

    def test_malformed_rows_still_refuse(self):
        for bad in ({0: (0, "python.exe")}, {0: (12, "[System Process]")},
                    {False: (0, "[System Process]")}, {0: (False, "[System Process]")},
                    {-1: (0, "bad")},
                    {8: (0, "")}, {8: [0, "python.exe"]}):
            with self.subTest(bad=bad), self.assertRaises(OSError):
                _validated_table(lambda: {412: (4, "python.exe"), **bad})

    def test_empty_or_idle_only_is_not_process_evidence(self):
        for value in ({}, {0: (0, "[System Process]")}, None):
            with self.subTest(value=value), self.assertRaises(OSError):
                _validated_table(lambda: value)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": ["kaizen_components.reprose_engine.controllers.stop_control"],
}
