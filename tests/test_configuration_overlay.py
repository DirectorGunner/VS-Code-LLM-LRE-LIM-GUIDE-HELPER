"""A project's configuration.toml in its Kaizen folder over Kaizen's: the one reader in process with the roots patched to
scratch folders, and commands through the real kaizen.py as a child process over scratch roots
(tests/project_fixture.py)."""

from __future__ import annotations

import hashlib
import tomllib
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

from kaizen_components import configuration_settings, paths
from kaizen_components.denials import KaizenDenied
from tests.project_fixture import ScratchRoots, scratch_base

KAIZEN_FILE = (b'limit = 5\nname = "kaizen"\n\n[replaced]\nwhole = 1\n\n[table]\nfirst = 1\nsecond = 2\n\n'
               b'[table.inner]\ndeep = "kaizen"\nkeep = "kaizen"\n')
PROJECT_FILE = b'replaced = 7\n\n[table]\nsecond = 20\n\n[table.inner]\ndeep = "project"\n'


class OverlayReads(unittest.TestCase):
    """The reader with Kaizen's file in a scratch tool root and the project's in a scratch Kaizen folder."""

    def setUp(self):
        base = scratch_base(self, "overlay-")
        self.tool, self.data = base / "kaizen", base / "Kaizen_app"
        for folder in (self.tool, self.data):
            folder.mkdir()
        self.kaizen_file = self.tool / configuration_settings.FILENAME
        self.project_file = self.data / configuration_settings.FILENAME
        self.kaizen_file.write_bytes(KAIZEN_FILE)
        self.project_file.write_bytes(PROJECT_FILE)
        configuration_settings.forget()
        self.addCleanup(configuration_settings.forget)

    def selected(self, data_root: Path):
        return patch.multiple(paths, TOOL_ROOT=self.tool, DATA_ROOT=data_root)

    def test_a_nested_table_merges_key_by_key_and_any_other_value_replaces_kaizens_whole(self):
        with self.selected(self.data):
            read = configuration_settings.document()
        self.assertEqual(dict(read.values), {"limit": 5, "name": "kaizen", "replaced": 7, "table.first": 1,
                                             "table.second": 20, "table.inner.deep": "project",
                                             "table.inner.keep": "kaizen"})
        self.assertEqual(read.overrides, frozenset({"replaced", "table.second", "table.inner.deep"}))

    def test_source_of_names_the_project_file_for_an_overridden_key_and_kaizens_otherwise(self):
        with self.selected(self.data):
            sources = {key: configuration_settings.source_of(key)
                       for key in ("replaced", "table.second", "table.first", "limit")}
        self.assertEqual(sources, {"replaced": self.project_file, "table.second": self.project_file,
                                   "table.first": self.kaizen_file, "limit": self.kaizen_file})

    def test_kaizens_own_work_reads_kaizens_file_alone(self):
        with self.selected(self.tool):
            read = configuration_settings.document()
            source = configuration_settings.source_of("table.second")
        self.assertEqual((read.raw, read.values["table.second"], read.overrides, source),
                         (KAIZEN_FILE, 2, frozenset(), self.kaizen_file))

    def test_the_fingerprint_changes_when_either_file_changes(self):
        fingerprints = []
        for path, text in ((None, b""), (self.kaizen_file, KAIZEN_FILE + b"added = 1\n"),
                           (self.project_file, PROJECT_FILE + b"added = 2\n")):
            if path is not None:
                path.write_bytes(text)
            with self.selected(self.data):
                raw = configuration_settings.document().raw
            self.assertEqual(raw, self.kaizen_file.read_bytes() + b"\0" + self.project_file.read_bytes())
            fingerprints.append(hashlib.sha256(raw).hexdigest())
        self.assertEqual(len(set(fingerprints)), 3, fingerprints)

    def test_an_array_in_the_project_file_is_refused_naming_that_file(self):
        self.project_file.write_bytes(b'names = ["a", "b"]\n')
        with self.selected(self.data), self.assertRaises(KaizenDenied) as raised:
            shown = paths.shown_path(self.project_file), paths.shown_path(self.kaizen_file)
            configuration_settings.document()
        self.assertEqual((raised.exception.code, raised.exception.fields["source"]),
                         ("DENIED_CONFIGURATION_UNREADABLE", shown[0]))
        self.assertNotEqual(shown[0], shown[1])


class OverlayCommands(unittest.TestCase):
    """Commands run from an initialized project and from the scratch tool root."""

    def setUp(self):
        self.roots = ScratchRoots(scratch_base(self, "overlay-"))
        self.roots.reconcile()
        self.code = self.roots.code_folder("app")
        initialized = self.ok(self.code, "manage", "projects", "initialize")
        self.project_file = self.roots.projects / initialized["data_root"] / configuration_settings.FILENAME
        self.kaizen = tomllib.loads((self.roots.tool / configuration_settings.FILENAME).read_text(encoding="utf-8"))

    def ok(self, cwd: Path, *argv: str) -> dict[str, Any]:
        answer, exit_code = self.roots.run(cwd, *argv)
        self.assertEqual((answer.get("status"), exit_code), ("OK", 0), answer)
        return answer

    def recorded(self, cwd: Path, key: str) -> Any:
        """The value of key in the generation a command run from cwd records of what it reads."""

        self.ok(cwd, "manage", "configuration", "sync")
        return self.ok(cwd, "manage", "configuration", "return", "--id", key)["generations"][0]["value"]

    def test_a_project_setting_wins_from_the_project_and_the_tool_root_reads_kaizens_file_alone(self):
        target = self.kaizen["code_file"]["target_code_line_count"]
        self.project_file.write_bytes(f"[code_file]\ntarget_code_line_count = {target - 1}\n".encode("utf-8"))
        self.assertEqual(self.recorded(self.code, "code_file.target_code_line_count"), target - 1)
        self.assertEqual(self.recorded(self.code, "code_file.hard_code_line_count"),
                         self.kaizen["code_file"]["hard_code_line_count"])
        self.assertEqual(self.recorded(self.roots.tool, "code_file.target_code_line_count"), target)

    def test_verify_configuration_check_from_the_project_answers_on_the_merged_bytes(self):
        self.ok(self.code, "manage", "configuration", "sync")
        before = self.ok(self.code, "verify", "configuration", "check")
        self.assertTrue(before["recorded"], before)
        self.project_file.write_bytes(b'[project_note]\nowner = "kept"\n')
        after = self.ok(self.code, "verify", "configuration", "check")
        self.assertEqual((after["recorded"], after["declared_count"], after["added_since_recorded"]),
                         (False, before["declared_count"] + 1, ["project_note.owner"]))
        self.assertEqual(self.ok(self.roots.tool, "verify", "configuration", "check")["declared_count"],
                         before["declared_count"])


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "subprocess",
    "subjects": ["kaizen_components.configuration_settings"],
}


if __name__ == "__main__":
    unittest.main()
