"""manage projects initialize through the real kaizen.py as a child process over scratch roots
(tests/project_fixture.py): it makes a project's Kaizen folder, repairs what is missing, binds a code folder the
per-command check refuses, and writes nothing in the code folder."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import tomllib
import unittest
from pathlib import Path

from kaizen_components import project_head, project_selection
from tests.project_fixture import SEEDED_PAGES, ScratchRoots, scratch_base

SEEDED = ("db", "work", "docs", "generation", "user", "runtime", "lint", "graph", ".claude/settings.json",
          ".codex/config.toml", "configuration.toml", "db/kaizen.db", "docs/RULES_critical.md", "docs/BOOTSTRAP.md",
          "docs/LANGUAGE_MAP.md", "runtime/recorded_commit", *(f"docs/{page}" for page in SEEDED_PAGES))
# SQLite leaves these beside the database after any command that only reads it, manage harness status included.
READ_SIDECARS = ("db/kaizen.db-wal", "db/kaizen.db-shm")


def crt_001(data_root: str, project: str) -> str:
    """The owner's approved text of a project's first critical rule with the two folder names written in."""

    return (f"Every work artifact of this project lives in $DEVROOT/PROJECTS/{data_root}/: its databases, vectors, "
            f"work folders, documents, plans, and reports. The project folder $DEVROOT/{project}/ holds only "
            "commit-ready code and the folders the application itself reads and writes.")


def tree(folder: Path) -> dict[str, str]:
    """Every entry below a folder: a folder as 'dir', a file as its SHA-256."""

    return {path.relative_to(folder).as_posix(): "dir" if path.is_dir() else hashlib.sha256(path.read_bytes()).hexdigest()
            for path in folder.rglob("*")}


def differences(before: dict[str, str], after: dict[str, str]) -> list[str]:
    """The entries added, removed, or changed between two trees."""

    return sorted(name for name in before.keys() | after.keys() if before.get(name) != after.get(name))


class InitializeChecks(unittest.TestCase):
    def setUp(self):
        self.roots = ScratchRoots(scratch_base(self, "initialize-"))
        self.roots.reconcile()
        self.export = self.roots.tool / project_selection.EXPORT
        template = self.roots.tool / "_workspace" / "agent-kaizen-tools.code-workspace"
        template.parent.mkdir()
        template.write_text(json.dumps({
            "folders": [{"name": "Tool", "path": ".."}],
            "settings": {"editor.fontSize": 19, "python.terminal.activateEnvironment": False,
                         "terminal.integrated.env.windows": {"AGENT_KAIZEN_ROOT": "${workspaceFolder:Tool}"},
                         "search.exclude": {"**/__pycache__": True}}}), encoding="utf-8")

    def initialize(self, cwd: Path, outcome: str) -> dict:
        answer, exit_code = self.roots.run(cwd, "manage", "projects", "initialize")
        self.assertEqual((answer.get("status"), answer.get("outcome"), exit_code), ("OK", outcome, 0), answer)
        return answer

    def initialized(self, name: str = "app", git: bool = True) -> tuple[Path, Path]:
        code = self.roots.code_folder(name, git=git)
        answer = self.initialize(code, "registered")
        return code, self.roots.projects / answer["data_root"]

    def ready(self, cwd: Path) -> dict:
        answer, exit_code = self.roots.run(cwd, "manage", "harness", "status")
        self.assertEqual((answer.get("status"), exit_code), ("OK", 0), answer)
        return answer

    def refused(self, cwd: Path, code: str, **fields: str | list[str]) -> dict:
        answer, exit_code = self.roots.run(cwd, "manage", "harness", "status")
        self.assertEqual((answer.get("code"), exit_code), (code, 2), answer)
        for key, value in fields.items():
            self.assertEqual(answer.get(key), value, key)
        return answer

    def pointers(self) -> dict[str, dict]:
        return {row["project"]: row for row in json.loads(self.export.read_text(encoding="utf-8"))["projects"]}

    def test_initialize_makes_every_folder_and_seeded_file_and_writes_nothing_in_the_code_folder(self):
        code = self.roots.code_folder("app")
        before = tree(code)
        answer = self.initialize(code, "registered")
        data = self.roots.projects / "Kaizen_app"
        self.assertEqual(answer["data_root"], data.name)
        self.assertEqual([path for path in SEEDED if not (data / path).exists()], [])
        for page in SEEDED_PAGES:
            if page != "DEFINITIONS.md":
                self.assertEqual((data / "docs" / page).read_bytes(), (self.roots.tool / "docs" / page).read_bytes(), page)
        definitions = (data / "docs/DEFINITIONS.md").read_bytes()
        self.assertIn(b"A bounded unit of retained information.\r\n", definitions)
        self.assertNotIn(b"KAIZEN_governance.md", definitions)
        self.assertIn(b"(RULES_critical.md)", definitions)
        self.assertTrue((data / "docs/doctrine_manifest.json").is_file())
        for output in ("AGENTS.md", "CLAUDE.md"):
            self.assertIn(crt_001(data.name, "app"), (data / output).read_text(encoding="utf-8"))
        self.assertEqual((data / "configuration.toml").read_bytes(), b"")
        claude = json.loads((data / ".claude" / "settings.json").read_text(encoding="utf-8"))
        self.assertEqual(claude["permissions"]["additionalDirectories"], [str(code)])
        codex = tomllib.loads((data / ".codex" / "config.toml").read_text(encoding="utf-8"))
        self.assertEqual(codex["sandbox_workspace_write"]["writable_roots"], [str(code)])
        workspace_path = data / "_workspace" / "project.code-workspace"
        workspace = json.loads(workspace_path.read_text(encoding="utf-8"))
        self.assertEqual([(workspace_path.parent / entry["path"]).resolve() for entry in workspace["folders"]],
                         [data, code])
        settings = workspace["settings"]
        self.assertEqual(settings["editor.fontSize"], 19)
        self.assertFalse(settings["python.terminal.activateEnvironment"])
        reference = "${workspaceFolder:" + data.name + "}"
        self.assertEqual(Path(settings["terminal.integrated.env.windows"]["AGENT_KAIZEN_ROOT"].replace(
            reference, str(data))).resolve(), self.roots.tool)
        self.assertIn("_workspace/project.code-workspace", answer["created"])
        self.assertIn("open_app_vscode.cmd", answer["created"])
        self.assertIn(b'cd /d "%~dp0"', (data / "open_app_vscode.cmd").read_bytes())
        self.assertEqual(project_head.recorded(data), (self.roots.git(code, "rev-parse", "HEAD"), None))
        pointer = self.pointers()["app"]
        self.assertEqual((pointer["data_root"], pointer["identity"]), (data.name, project_selection.identity(code)))
        self.assertIn(crt_001("Kaizen_app", "app"), (data / "docs" / "RULES_critical.md").read_text(encoding="utf-8"))
        self.assertEqual(tree(code), before)

    def test_a_project_plan_names_the_seeded_definition_and_rule(self):
        code, data = self.initialized()
        allocated, exit_code = self.roots.run(data, "scope", "plan", "create", "--initialize", "seeded_ids_check")
        self.assertEqual((allocated.get("status"), exit_code), ("OK", 0), allocated)
        request = data / allocated["plan_initialize_path"]
        request.write_bytes(json.dumps({"title": "Seeded ids plan", "summary": "A plan naming the seeded items.",
                                        "doctrine_ids": ["DIC-001", "CRT-001"]}).encode("utf-8"))
        (data / allocated["tasklist_path"]).write_bytes(json.dumps({"tasks": [{
            "title": "Write the notes", "summary": "Create the notes file.", "action": "create",
            "target": "$SOURCE_ROOT/NOTES.md"}]}).encode("utf-8"))
        answer, exit_code = self.roots.run(data, "scope", "plan", "create", "--input_json", str(request))
        self.assertEqual((answer.get("status"), exit_code), ("OK", 0), answer)
        self.assertEqual(self.ready(code)["plans_ready"], 1)

    def test_missing_manifest_is_recovered_from_published_project_records(self):
        code, data = self.initialized()
        path = data / "docs/doctrine_manifest.json"
        expected = path.read_bytes()
        path.unlink()
        self.assertIn("docs/doctrine_manifest.json", self.initialize(code, "repaired")["created"])
        self.assertEqual(path.read_bytes(), expected)
        self.assertEqual(self.ready(data)["doctrine_drift"], [])

    def test_bootstrap_render_writes_crt_001_under_the_critical_section(self):
        code, data = self.initialized()
        before = tree(code)
        planned, exit_code = self.roots.run(data, "manage", "bootstrap", "sync")
        self.assertEqual((planned.get("status"), exit_code), ("OK", 0), planned)
        for argv in (("manage", "bootstrap", "sync", "--apply", "--confirm_plan", planned["confirm_plan"]),
                     ("manage", "bootstrap", "render")):
            answer, exit_code = self.roots.run(data, *argv)
            self.assertEqual((answer.get("status"), exit_code), ("OK", 0), answer)
        for output in ("CLAUDE.md", "AGENTS.md"):
            with self.subTest(output=output):
                text = (data / output).read_text(encoding="utf-8")
                critical, rule = text.find("## Critical Rules and Definitions"), text.find(crt_001(data.name, "app"))
                self.assertTrue(0 <= critical < rule < text.find("## Project Rules and Definitions"), text)
                self.assertNotIn("\n\n\n", text)
        self.assertEqual(self.ready(data)["doctrine_drift"], [])
        self.assertEqual(tree(code), before)

    def test_a_second_initialize_changes_no_byte(self):
        code, data = self.initialized()
        code_before, data_before, export_before = tree(code), tree(data), self.export.read_bytes()
        self.assertEqual(self.initialize(code, "repaired")["created"], [])
        changed = [name for name in differences(data_before, tree(data)) if name not in READ_SIDECARS]
        self.assertEqual((differences(code_before, tree(code)), changed), ([], []))
        self.assertEqual(self.export.read_bytes(), export_before)

    def test_existing_project_repairs_editor_artifacts_and_follows_a_rename(self):
        code, data = self.initialized("source with spaces", git=False)
        code_before = tree(code)
        workspace_path = data / "_workspace" / "project.code-workspace"
        launcher_path = data / "open_source with spaces_vscode.cmd"
        workspace_path.unlink()
        launcher_path.unlink()
        answer = self.initialize(code, "repaired")
        self.assertEqual(set(answer["created"]), {"_workspace/project.code-workspace", launcher_path.name})
        self.assertEqual(tree(code), code_before)
        renamed = code.with_name("renamed source")
        code.rename(renamed)
        self.ready(renamed)
        renamed_data = data.with_name("Kaizen_renamed source")
        workspace_path = renamed_data / "_workspace" / "project.code-workspace"
        workspace = json.loads(workspace_path.read_text(encoding="utf-8"))
        self.assertEqual([(workspace_path.parent / entry["path"]).resolve() for entry in workspace["folders"]],
                         [renamed_data, renamed])
        settings = workspace["settings"]
        self.assertEqual(settings["editor.fontSize"], 19)
        self.assertEqual(Path(settings["terminal.integrated.env.windows"]["AGENT_KAIZEN_ROOT"].replace(
            "${workspaceFolder:" + renamed_data.name + "}", str(renamed_data))).resolve(), self.roots.tool)
        self.assertFalse((renamed_data / launcher_path.name).exists())
        self.assertTrue((renamed_data / "open_renamed source_vscode.cmd").is_file())
        self.assertEqual(tree(renamed), code_before)

    def test_a_removed_docs_folder_is_restored(self):
        code, data = self.initialized()
        before, drift = tree(data / "docs"), self.ready(code)["doctrine_drift"]
        shutil.rmtree(data / "docs")
        self.refused(code, "DENIED_PROJECT_FOLDERS_MISSING", missing=["docs"])
        self.assertIn("docs", self.initialize(code, "repaired")["created"])
        self.assertEqual(differences(before, tree(data / "docs")), [])
        self.assertEqual(self.ready(code)["doctrine_drift"], drift)

    def test_initialize_binds_a_code_folder_the_check_refuses(self):
        code, data = self.initialized()
        for arguments in (("checkout", "--quiet", "--orphan", "fresh"), ("commit", "--quiet", "-m", "orphan root"),
                          ("branch", "--quiet", "-D", "main"), ("reflog", "expire", "--expire=now", "--all"),
                          ("gc", "--quiet", "--prune=now")):
            self.roots.git(code, *arguments)
        plain, plain_data = self.initialized("plain", git=False)
        replacement = self.roots.code_folder("plain_replacement", git=False)
        shutil.rmtree(plain)
        os.rename(replacement, plain)
        for folder, differs in ((code, "recorded_commit"), (plain, "identity")):
            with self.subTest(differs=differs):
                self.refused(folder, "DENIED_PROJECT_MISMATCH", differs=differs)
                self.initialize(folder, "rebound")
                self.ready(folder)
        self.assertEqual(project_head.recorded(data)[0], self.roots.git(code, "rev-parse", "HEAD"))
        self.assertEqual(self.pointers()["plain"]["identity"], project_selection.identity(plain))
        self.assertEqual(project_head.recorded(plain_data), (None, None))

    def test_a_project_whose_kaizen_folder_was_deleted_is_registered_again(self):
        code, data = self.initialized()
        former = self.pointers()["app"]["project_id"]
        shutil.rmtree(data)
        self.refused(code, "DENIED_PROJECT_UNINITIALIZED", project="app")
        self.assertEqual(self.initialize(code, "registered")["data_root"], data.name)
        self.assertEqual([path for path in SEEDED if not (data / path).exists()], [])
        exported = json.loads(self.export.read_text(encoding="utf-8"))["projects"]
        self.assertEqual([row["project"] for row in exported], ["app"])
        self.assertNotEqual(exported[0]["project_id"], former)
        self.ready(code)

    def test_initialize_from_the_tool_root_is_refused(self):
        answer, exit_code = self.roots.run(self.roots.tool, "manage", "projects", "initialize")
        self.assertEqual((answer.get("code"), exit_code), ("DENIED_PROJECT_INITIALIZE_KAIZEN", 2), answer)
        self.assertTrue(answer.get("required_action"))
        self.assertEqual(list(self.roots.projects.iterdir()), [])

    def test_an_unregistered_kaizen_folder_is_left_unchanged_and_the_project_takes_the_next_suffix(self):
        orphan = self.roots.projects / "Kaizen_app"
        orphan.mkdir()
        (orphan / "note.md").write_bytes(b"no pointer names this folder\n")
        before = tree(orphan)
        code, data = self.initialized()
        self.assertEqual(data.name, "Kaizen_app_2")
        self.assertEqual(tree(orphan), before)
        self.assertIn(crt_001("Kaizen_app_2", "app"), (data / "docs" / "RULES_critical.md").read_text(encoding="utf-8"))

    def test_a_seeding_step_that_fails_after_the_pointer_is_completed_by_a_second_initialize(self):
        page = self.roots.tool / "docs" / "COMPACTION.md"
        aside = self.roots.base / "COMPACTION.md"
        os.rename(page, aside)
        code = self.roots.code_folder("app")
        answer, exit_code = self.roots.run(code, "manage", "projects", "initialize")
        self.assertNotEqual((answer.get("status"), exit_code), ("OK", 0), answer)
        data = self.roots.projects / "Kaizen_app"
        self.assertEqual(self.pointers()["app"]["data_root"], data.name)
        self.assertFalse((data / "docs" / "COMPACTION.md").exists())
        os.rename(aside, page)
        self.assertIn("docs/COMPACTION.md", self.initialize(code, "repaired")["created"])
        self.assertEqual([path for path in SEEDED if not (data / path).exists()], [])
        self.assertEqual(project_head.recorded(data)[0], self.roots.git(code, "rev-parse", "HEAD"))
        self.ready(code)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "subprocess",
    "subjects": ["kaizen_components.manage.project_initialize"],
}


if __name__ == "__main__":
    unittest.main()
