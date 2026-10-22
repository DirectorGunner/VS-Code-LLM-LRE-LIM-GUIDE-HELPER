"""The project registry and the host settings in process over scratch roots (tests/project_fixture.py): the registry
writes the pointer table of a scratch control database and its export, and the host settings files of a scratch Kaizen
folder are made once and follow a renamed code folder."""

from __future__ import annotations

import json
import os
import sqlite3
import tomllib
import unittest
from unittest.mock import Mock, patch

from kaizen_components import project_hosts, project_registry, project_selection
from kaizen_components.database_lifecycle import schema_connections
from kaizen_components.denials import KaizenDenied
from tests.project_fixture import ScratchRoots, scratch_base

CREATED = "2026-10-07T10:00:00+00:00"
UPDATED = "2026-10-07T11:00:00+00:00"


class CommitRefused:
    """A control database connection whose COMMIT fails, as a full disk fails it."""

    def __init__(self, conn):
        self.conn = conn

    def execute(self, statement, *arguments):
        if statement == "COMMIT":
            raise sqlite3.OperationalError("disk I/O error")
        return self.conn.execute(statement, *arguments)

    def close(self):
        self.conn.close()


class RegistryChecks(unittest.TestCase):
    """The registry writes the database and the export of the scratch tool root, which the selection names."""

    def setUp(self):
        self.roots = ScratchRoots(scratch_base(self, "registry-"))
        self.export = self.roots.tool / project_selection.EXPORT
        selected = project_selection.Selection(project_selection.KAIZEN, project_selection.KAIZEN, self.roots.tool,
                                               self.roots.tool, self.roots.tool, None, None)
        for patcher in (patch.object(project_registry, "SELECTION", selected),
                        patch.dict(os.environ, {"DEVROOT": str(self.roots.devroot)})):
            patcher.start()
            self.addCleanup(patcher.stop)

    def pointer_table(self) -> None:
        conn = sqlite3.connect(self.roots.tool / project_selection.DATABASE)
        try:
            for statement in project_registry.POINTER_DDL:
                conn.execute(statement)
            conn.commit()
        finally:
            conn.close()

    def kaizen_folders(self, *names: str) -> None:
        for name in names:
            (self.roots.projects / name).mkdir()

    def exported(self) -> list[dict]:
        data = self.export.read_bytes()
        self.assertNotIn(b"\r", data)
        return json.loads(data)["projects"]

    def test_insert_answers_a_prj_id_and_writes_the_export_with_the_six_fields(self):
        self.pointer_table()
        self.kaizen_folders("Kaizen_app")
        with patch.object(schema_connections, "now", return_value=CREATED):
            pointer = project_registry.insert("app", "Kaizen_app", "7:42")
        self.assertRegex(pointer["project_id"], r"^prj_\d{14}_[0-9a-f]{10}$")
        self.assertEqual(pointer, {"project_id": pointer["project_id"], "project": "app", "data_root": "Kaizen_app",
                                   "identity": "7:42", "created_at": CREATED, "updated_at": CREATED})
        self.assertEqual(self.exported(), [pointer])
        self.assertEqual(list(self.exported()[0]), list(project_selection.POINTER_COLUMNS))
        self.assertEqual(project_selection.read_database_pointers(self.roots.tool), [pointer])

    def test_update_changes_only_the_named_fields_and_the_updated_time_and_moves_the_folder_inside_its_write(self):
        self.pointer_table()
        self.kaizen_folders("Kaizen_app")
        with patch.object(schema_connections, "now", return_value=CREATED):
            pointer = project_registry.insert("app", "Kaizen_app", "7:42")
        source, target = self.roots.projects / "Kaizen_app", self.roots.projects / "Kaizen_web"
        with patch.object(schema_connections, "now", return_value=UPDATED):
            updated = project_registry.update(pointer["project_id"], move=lambda: os.rename(source, target),
                                              undo=lambda: os.rename(target, source), project="web",
                                              data_root="Kaizen_web")
        expected = {**pointer, "project": "web", "data_root": "Kaizen_web", "updated_at": UPDATED}
        self.assertEqual(updated, expected)
        self.assertEqual((source.exists(), target.is_dir()), (False, True))
        self.assertEqual(self.exported(), [expected])
        self.assertEqual(project_selection.read_database_pointers(self.roots.tool), [expected])

    def test_an_insert_first_deletes_a_gone_pointer_carrying_its_project_and_kaizen_folder(self):
        self.pointer_table()
        project_registry.insert("app", "Kaizen_app", "7:42")
        renewed = project_registry.insert("app", "Kaizen_app", "7:43")
        self.assertEqual(project_selection.read_database_pointers(self.roots.tool), [renewed])
        self.assertEqual(self.exported(), [renewed])

    def test_two_pointers_may_carry_one_code_folder_name(self):
        self.pointer_table()
        self.kaizen_folders("Kaizen_app", "Kaizen_app_2")
        older = project_registry.insert("app", "Kaizen_app", "7:42")
        renamed = project_registry.insert("app", "Kaizen_app_2", "7:43")
        self.assertEqual(sorted(self.exported(), key=lambda row: row["data_root"]), [older, renamed])

    def test_a_rename_whose_move_is_refused_changes_nothing(self):
        self.pointer_table()
        self.kaizen_folders("Kaizen_app")
        pointer = project_registry.insert("app", "Kaizen_app", "7:42")
        export, undo = self.export.read_bytes(), Mock()
        with self.assertRaises(OSError):
            project_registry.update(pointer["project_id"], move=Mock(side_effect=OSError(32, "in use")), undo=undo,
                                    project="web", data_root="Kaizen_web")
        undo.assert_not_called()
        self.assertEqual((self.export.read_bytes(), project_selection.read_database_pointers(self.roots.tool)),
                         (export, [pointer]))
        self.assertTrue((self.roots.projects / "Kaizen_app").is_dir())

    def test_a_rename_whose_write_does_not_commit_moves_the_folder_back(self):
        self.pointer_table()
        self.kaizen_folders("Kaizen_app")
        pointer = project_registry.insert("app", "Kaizen_app", "7:42")
        export = self.export.read_bytes()
        source, target = self.roots.projects / "Kaizen_app", self.roots.projects / "Kaizen_web"
        connect = schema_connections._connect_write
        with patch.object(schema_connections, "_connect_write",
                          side_effect=lambda **options: CommitRefused(connect(**options))), \
                self.assertRaises(sqlite3.OperationalError):
            project_registry.update(pointer["project_id"], move=lambda: os.rename(source, target),
                                    undo=lambda: os.rename(target, source), project="web", data_root="Kaizen_web")
        self.assertEqual((source.is_dir(), target.exists()), (True, False))
        self.assertEqual((self.export.read_bytes(), project_selection.read_database_pointers(self.roots.tool)),
                         (export, [pointer]))

    def test_a_pointer_whose_kaizen_folder_is_gone_is_deleted_by_the_next_write(self):
        self.pointer_table()
        self.kaizen_folders("Kaizen_app", "Kaizen_web")
        project_registry.insert("app", "Kaizen_app", "7:42")
        (self.roots.projects / "Kaizen_app").rmdir()
        kept = project_registry.insert("web", "Kaizen_web", "7:43")
        self.assertEqual(project_selection.read_database_pointers(self.roots.tool), [kept])
        self.assertEqual(self.exported(), [kept])

    def test_a_write_without_the_pointer_table_is_refused_and_writes_no_export(self):
        sqlite3.connect(self.roots.tool / project_selection.DATABASE).close()
        self.kaizen_folders("Kaizen_app")
        with self.assertRaises(KaizenDenied) as raised:
            project_registry.insert("app", "Kaizen_app", "7:42")
        self.assertEqual(raised.exception.code, "DENIED_PROJECT_REGISTRY_UNAVAILABLE")
        self.assertTrue(raised.exception.fields.get("required_action"))
        self.assertFalse(self.export.exists())


class HostSettingsChecks(unittest.TestCase):
    def setUp(self):
        self.roots = ScratchRoots(scratch_base(self, "hosts-"))
        self.code = self.roots.code_folder("app", git=False)
        self.data = self.roots.projects / "Kaizen_app"
        self.data.mkdir()
        self.claude = self.data / project_hosts.CLAUDE_SETTINGS
        self.codex = self.data / project_hosts.CODEX_CONFIG

    def test_write_makes_both_files_once_and_leaves_an_existing_file_untouched(self):
        self.assertEqual(project_hosts.write(self.data, self.code), [self.claude, self.codex])
        for path in (self.claude, self.codex):
            self.assertNotIn(b"\r", path.read_bytes())
        self.assertEqual(json.loads(self.claude.read_text(encoding="utf-8")),
                         {"permissions": {"additionalDirectories": [str(self.code)]}})
        codex = tomllib.loads(self.codex.read_text(encoding="utf-8"))
        self.assertEqual(codex["sandbox_workspace_write"], {"writable_roots": [str(self.code)]})
        self.assertEqual(codex["experimental_compact_prompt_file"], "../docs/COMPACTION.md")
        self.assertEqual(project_hosts.write(self.data, self.code), [])
        self.claude.write_bytes(b'{"model": "owner choice"}\n')
        self.codex.unlink()
        self.assertEqual(project_hosts.write(self.data, self.code), [self.codex])
        self.assertEqual(self.claude.read_bytes(), b'{"model": "owner choice"}\n')

    def test_rewrite_moves_the_code_folder_entry_and_keeps_an_owner_setting(self):
        project_hosts.write(self.data, self.code)
        shared = str(self.roots.devroot / "shared")
        settings = json.loads(self.claude.read_text(encoding="utf-8"))
        settings["permissions"]["additionalDirectories"].append(shared)
        settings["model"] = "owner choice"
        self.claude.write_bytes((json.dumps(settings, indent=2) + "\n").encode("utf-8"))
        self.codex.write_bytes(self.codex.read_bytes() + b"\n[owner]\nchoice = 'kept'\n")
        renamed = self.roots.devroot / "web"
        os.rename(self.code, renamed)
        self.assertEqual(project_hosts.rewrite(self.data, self.code, renamed), [self.claude, self.codex])
        self.assertEqual(json.loads(self.claude.read_text(encoding="utf-8")),
                         {"permissions": {"additionalDirectories": [str(renamed), shared]}, "model": "owner choice"})
        codex = tomllib.loads(self.codex.read_text(encoding="utf-8"))
        self.assertEqual((codex["sandbox_workspace_write"], codex["owner"]),
                         ({"writable_roots": [str(renamed)]}, {"choice": "kept"}))
        self.assertEqual(project_hosts.rewrite(self.data, self.code, renamed), [])


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "database",
    "subjects": ["kaizen_components.project_registry", "kaizen_components.project_hosts"],
}


if __name__ == "__main__":
    unittest.main()
