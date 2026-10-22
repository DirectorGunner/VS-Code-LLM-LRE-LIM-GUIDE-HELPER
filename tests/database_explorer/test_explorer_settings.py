"""Focused checks for the explorer settings file, with no toolkit: a missing file answers the defaults without a
reason; a file that cannot be read, invalid JSON, a document that is not one object, an unknown or missing setting, a
value outside its choices, and a font size that is not a whole number in range each answer the defaults with a reason
naming the file and the fault and leave the file as it was; every theme, size, and weight round-trips through a save
into a directory the save creates; and neither a save nor a failed save leaves a temporary file."""

from __future__ import annotations

import unittest
from itertools import product

from kaizen_components import paths
from kaizen_components.database_explorer import explorer_settings, explorer_theme
from kaizen_components.database_explorer.explorer_settings import DEFAULTS, ExplorerSettings, load, save
from tests.database_explorer.explorer_fixture import scratch_directory

SIZE_FAULT = "not a whole number from 8 to 20"
FAULTS = (
    ("[]", "the file does not hold one JSON object"),
    ('{"theme": "dark", "font_size": 10, "font_weight": "regular", "colour": "red"}', "colour is not a setting"),
    ('{"theme": "dark", "font_size": 10}', "font_weight is missing"),
    ('{"theme": "sepia", "font_size": 10, "font_weight": "regular"}', 'theme is "sepia", not one of dark, light'),
    ('{"theme": "dark", "font_size": 10, "font_weight": 700}',
     "font_weight is 700, not one of light, semilight, regular, semibold, bold"),
    ('{"theme": "dark", "font_size": 7, "font_weight": "regular"}', f"font_size is 7, {SIZE_FAULT}"),
    ('{"theme": "dark", "font_size": 21, "font_weight": "regular"}', f"font_size is 21, {SIZE_FAULT}"),
    ('{"theme": "dark", "font_size": 10.5, "font_weight": "regular"}', f"font_size is 10.5, {SIZE_FAULT}"),
    ('{"theme": "dark", "font_size": true, "font_weight": "regular"}', f"font_size is true, {SIZE_FAULT}"),
    ('{"theme": "dark", "font_size": "12", "font_weight": "regular"}', f'font_size is "12", {SIZE_FAULT}'),
)
INVALID_JSON_REASON = "Expecting property name enclosed in double quotes: line 1 column 2 (char 1)"
SAVED_DEFAULTS = b'{\n  "theme": "dark",\n  "font_size": 10,\n  "font_weight": "regular"\n}\n'


class ExplorerSettingsChecks(unittest.TestCase):
    def setUp(self):
        self.directory = scratch_directory(self)
        self.path = self.directory / explorer_settings.SETTINGS_FILE_NAME

    def test_a_missing_file_answers_the_defaults_without_a_reason(self):
        self.assertEqual(load(self.path), (DEFAULTS, ""))
        self.assertEqual(DEFAULTS, ExplorerSettings("dark", 10, "regular"))
        self.assertEqual(explorer_settings.SETTING_NAMES, ("theme", "font_size", "font_weight"))
        self.assertEqual(DEFAULTS.tokens(), explorer_theme.DARK)
        self.assertFalse(self.path.exists())

    def test_an_unreadable_file_or_invalid_json_answers_the_defaults_with_the_reason(self):
        self.path.mkdir()
        settings, reason = load(self.path)
        self.assertEqual(settings, DEFAULTS)
        self.assertTrue(reason.startswith(f"Settings not loaded from {paths.shown_path(self.path)}: "
                                          "the file could not be read: "), reason)
        undecodable = self.directory / "undecodable.json"
        undecodable.write_bytes(b"\xff\xfe{")
        settings, reason = load(undecodable)
        self.assertEqual(settings, DEFAULTS)
        self.assertTrue(reason.startswith(f"Settings not loaded from {paths.shown_path(undecodable)}: "
                                          "the file could not be read: "), reason)
        invalid = self.directory / "invalid.json"
        invalid.write_bytes(b"{")
        self.assertEqual(load(invalid), (DEFAULTS, f"Settings not loaded from {paths.shown_path(invalid)}: "
                                                   f"the file is not valid JSON: {INVALID_JSON_REASON}"))
        self.assertEqual((undecodable.read_bytes(), invalid.read_bytes()), (b"\xff\xfe{", b"{"))

    def test_a_document_outside_the_settings_answers_the_defaults_with_the_fault(self):
        for document, fault in FAULTS:
            self.path.write_bytes(document.encode("utf-8"))
            self.assertEqual(load(self.path), (DEFAULTS, f"Settings not loaded from {paths.shown_path(self.path)}: {fault}"),
                             document)
            self.assertEqual(self.path.read_bytes(), document.encode("utf-8"))

    def test_every_setting_round_trips_through_a_save_that_creates_its_directory(self):
        path = self.directory / "runtime" / "database_explorer" / explorer_settings.SETTINGS_FILE_NAME
        for theme, size, weight in product(explorer_theme.THEME_NAMES, explorer_theme.FONT_SIZES,
                                           explorer_theme.FONT_WEIGHT_NAMES):
            settings = ExplorerSettings(theme, size, weight)
            self.assertEqual(save(path, settings), "", settings)
            self.assertEqual(load(path), (settings, ""), settings)
        self.assertEqual(save(path, DEFAULTS), "")
        self.assertEqual(path.read_bytes(), SAVED_DEFAULTS)
        self.assertEqual([entry.name for entry in path.parent.iterdir()], [path.name])

    def test_a_failed_save_answers_the_reason_and_leaves_no_temporary_file(self):
        self.path.mkdir()
        reason = save(self.path, DEFAULTS)
        self.assertTrue(reason.startswith(f"Settings not saved to {paths.shown_path(self.path)}: "), reason)
        self.assertEqual(([entry.name for entry in self.directory.iterdir()], list(self.path.iterdir())),
                         ([self.path.name], []))
        blocked = self.directory / "blocked"
        blocked.write_bytes(b"")
        nested = blocked / explorer_settings.SETTINGS_FILE_NAME
        reason = save(nested, DEFAULTS)
        self.assertTrue(reason.startswith(f"Settings not saved to {paths.shown_path(nested)}: "), reason)
        self.assertEqual(sorted(entry.name for entry in self.directory.iterdir()), sorted([self.path.name, blocked.name]))
        self.assertEqual(blocked.read_bytes(), b"")


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": [
        "kaizen_components.database_explorer.explorer_settings",
        "kaizen_components.database_explorer.explorer_theme",
    ],
}


if __name__ == "__main__":
    unittest.main()
