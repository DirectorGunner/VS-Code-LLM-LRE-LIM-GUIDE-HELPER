"""Project editor artifacts: relative roots, preservation, repair and source/data folder renames."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from kaizen_components import project_vscode
from tests.project_fixture import scratch_base


class ProjectWorkspaceChecks(unittest.TestCase):
    def setUp(self):
        self.base = scratch_base(self, "vscode-")
        self.code = self.base / "Application & tools"
        self.data = self.base / "PROJECTS" / "Kaizen_Application & tools"
        self.code.mkdir()
        self.data.mkdir(parents=True)
        self.workspace = self.data / project_vscode.WORKSPACE
        self.launcher = self.data / project_vscode.launcher_name(self.code)
        self.tool = self.base / "agent-kaizen"
        self.template_path = self.tool / project_vscode.TOOL_WORKSPACE
        self.template_path.parent.mkdir(parents=True)
        self.template = {
            "folders": [{"name": "Agent Kaizen", "path": ".."}, {"name": "SKILLS", "path": "../../SKILLS"}],
            "settings": {
                "terminal.integrated.cwd": "${workspaceFolder:Agent Kaizen}",
                "terminal.integrated.defaultProfile.windows": "Agent Kaizen Developer PowerShell",
                "terminal.integrated.profiles.windows": {
                    "Agent Kaizen Developer PowerShell": {
                        "path": "powershell.exe", "args": [
                            "-NoExit", "-ExecutionPolicy", "Bypass", "-Command",
                            "$projectRoot=(Resolve-Path '${workspaceFolder:Agent Kaizen}').Path; "
                            "$pythonActivate='${workspaceFolder:Agent Kaizen}/../Python/venvs/kaizen/Scripts/Activate.ps1'; "
                            "& $pythonActivate; Set-Location $projectRoot"]},
                    "PowerShell": {"source": "PowerShell"}},
                "terminal.integrated.env.windows": {
                    "AGENT_KAIZEN_ROOT": "${workspaceFolder:Agent Kaizen}",
                    "AGENT_KAIZEN_VENV": "${workspaceFolder:Agent Kaizen}/../Python/venvs/kaizen"},
                "python.defaultInterpreterPath":
                    "${workspaceFolder:Agent Kaizen}/../Python/venvs/kaizen/Scripts/python.exe",
                "python.terminal.activateEnvironment": False,
                "files.exclude": {"**/__pycache__": True},
                "search.exclude": {"**/__pycache__": True},
                "editor.fontSize": 19,
                "example.paths": ["${workspaceFolder:SKILLS}", "${workspaceFolder}/docs"],
            }}
        self.template_path.write_text(json.dumps(self.template), encoding="utf-8")

    def read_workspace(self):
        return json.loads(self.workspace.read_text(encoding="utf-8"))

    def write(self):
        return project_vscode.write(self.data, self.code, self.tool)

    def resolve_reference(self, value: str, root: Path | None = None) -> Path:
        root = root or self.data
        return Path(value.replace("${workspaceFolder:" + root.name + "}", str(root))).resolve()

    def test_workspace_resolves_both_roots_and_terminals_start_in_data(self):
        created = self.write()
        self.assertEqual(created, [self.workspace, self.launcher])
        self.assertEqual(self.workspace.relative_to(self.data).as_posix(), "_workspace/project.code-workspace")
        self.assertEqual(list(self.workspace.parent.iterdir()), [self.workspace])
        workspace = self.read_workspace()
        self.assertEqual([(self.workspace.parent / item["path"]).resolve() for item in workspace["folders"]],
                         [self.data, self.code])
        self.assertTrue(all(not Path(item["path"]).is_absolute() for item in workspace["folders"]))
        self.assertEqual(workspace["settings"]["terminal.integrated.cwd"],
                         "${workspaceFolder:" + self.data.name + "}")
        self.assertEqual(list(self.code.iterdir()), [])
        launcher = self.launcher.read_bytes()
        self.assertIn(b'set "WS=%~dp0_workspace\\project.code-workspace"\r\n', launcher)
        self.assertIn(b'start "" "%VSCODE_EXE%" "%WS%"\r\n', launcher)
        self.assertIn(b"DisableDelayedExpansion", launcher)
        self.assertNotIn(b"set PATH", launcher)
        self.assertNotIn(b"\n", launcher.replace(b"\r\n", b""))

    def test_settings_inherit_profiles_shared_tools_and_editor_options(self):
        before = self.template_path.read_bytes()
        self.write()
        settings = self.read_workspace()["settings"]
        for key in ("terminal.integrated.defaultProfile.windows", "python.terminal.activateEnvironment",
                    "files.exclude", "search.exclude", "editor.fontSize"):
            self.assertEqual(settings[key], self.template["settings"][key])
        environment = settings["terminal.integrated.env.windows"]
        self.assertEqual(self.resolve_reference(environment["AGENT_KAIZEN_ROOT"]), self.tool)
        expected_venv = self.base / "Python" / "venvs" / "kaizen"
        self.assertEqual(self.resolve_reference(environment["AGENT_KAIZEN_VENV"]), expected_venv)
        self.assertEqual(self.resolve_reference(settings["python.defaultInterpreterPath"]),
                         expected_venv / "Scripts" / "python.exe")
        self.assertEqual(self.resolve_reference(environment["KAIZEN_PROJECT_ROOT"]), self.data)
        profile = settings["terminal.integrated.profiles.windows"]["Agent Kaizen Developer PowerShell"]
        self.assertEqual(profile["args"][:4], ["-NoExit", "-ExecutionPolicy", "Bypass", "-Command"])
        self.assertIn("$env:AGENT_KAIZEN_ROOT", profile["args"][-1])
        self.assertIn("Join-Path $env:AGENT_KAIZEN_VENV 'Scripts/Activate.ps1'", profile["args"][-1])
        self.assertTrue(profile["args"][-1].endswith("Set-Location -LiteralPath $projectRoot"))
        self.assertNotIn("${workspaceFolder:", profile["args"][-1])
        self.assertEqual(settings["terminal.integrated.profiles.windows"]["PowerShell"], {"source": "PowerShell"})
        self.assertEqual([self.resolve_reference(value) for value in settings["example.paths"]],
                         [self.base / "SKILLS", self.tool / "docs"])
        self.assertEqual(self.template_path.read_bytes(), before)

    def test_data_folder_quotes_stay_out_of_executable_terminal_command(self):
        data = self.data.with_name("Kaizen_O'Brien [planning]")
        data.mkdir()
        project_vscode.write(data, self.code, self.tool)
        settings = json.loads((data / project_vscode.WORKSPACE).read_text(encoding="utf-8"))["settings"]
        command = settings["terminal.integrated.profiles.windows"]["Agent Kaizen Developer PowerShell"]["args"][-1]
        self.assertNotIn("O'Brien", command)
        self.assertNotIn("${workspaceFolder:", command)
        self.assertEqual(self.resolve_reference(settings["terminal.integrated.env.windows"]["KAIZEN_PROJECT_ROOT"],
                                               data), data)

    def test_without_tool_workspace_shared_python_and_exclusions_are_still_seeded(self):
        self.template_path.unlink()
        self.write()
        settings = self.read_workspace()["settings"]
        self.assertEqual(self.resolve_reference(settings["python.defaultInterpreterPath"]).parent.parent,
                         self.base / "Python" / "venvs" / "kaizen")
        self.assertEqual(settings["files.exclude"], {"**/__pycache__": True})

    def test_reinitialize_preserves_custom_files_and_repairs_only_the_missing_file(self):
        self.write()
        customized = b'{"folders": [], "settings": {"editor.fontSize": 17}}\n'
        launcher = b"@echo off\r\nrem owner launcher\r\n"
        self.workspace.write_bytes(customized)
        self.launcher.write_bytes(launcher)
        self.assertEqual(self.write(), [])
        self.assertEqual(self.workspace.read_bytes(), customized)
        self.assertEqual(self.launcher.read_bytes(), launcher)
        self.launcher.unlink()
        self.assertEqual(self.write(), [self.launcher])
        self.assertEqual(self.workspace.read_bytes(), customized)
        self.workspace.unlink()
        self.workspace.parent.rmdir()
        launcher = self.launcher.read_bytes()
        self.assertEqual(self.write(), [self.workspace])
        self.assertEqual(self.launcher.read_bytes(), launcher)

    def test_rename_follows_both_roots_and_keeps_custom_settings_and_launcher(self):
        self.write()
        workspace = self.read_workspace()
        workspace["settings"]["editor.fontSize"] = 17
        workspace["settings"]["example.source"] = "${workspaceFolder:" + self.code.name + "}/src"
        workspace["folders"].append({"name": "Other tools", "path": "../../other"})
        self.workspace.write_text(json.dumps(workspace), encoding="utf-8")
        launcher_bytes = self.launcher.read_bytes() + b"rem owner customization\r\n"
        self.launcher.write_bytes(launcher_bytes)
        renamed = self.code.with_name("Renamed project")
        renamed_data = self.data.with_name("Kaizen_Renamed project")
        self.code.rename(renamed)
        self.data.rename(renamed_data)
        project_vscode.rewrite(renamed_data, self.code, renamed, self.data.name)
        workspace_path = renamed_data / project_vscode.WORKSPACE
        workspace = json.loads(workspace_path.read_text(encoding="utf-8"))
        self.assertEqual([(workspace_path.parent / item["path"]).resolve() for item in workspace["folders"][:2]],
                         [renamed_data, renamed])
        self.assertEqual([item["name"] for item in workspace["folders"][:2]], [renamed_data.name, renamed.name])
        self.assertEqual(workspace["settings"]["terminal.integrated.cwd"],
                         "${workspaceFolder:" + renamed_data.name + "}")
        self.assertEqual(workspace["settings"]["editor.fontSize"], 17)
        settings = workspace["settings"]
        self.assertEqual(self.resolve_reference(settings["terminal.integrated.env.windows"]["AGENT_KAIZEN_ROOT"],
                                               renamed_data), self.tool)
        self.assertEqual(self.resolve_reference(settings["terminal.integrated.env.windows"]["KAIZEN_PROJECT_ROOT"],
                                               renamed_data), renamed_data)
        self.assertEqual(settings["example.source"], "${workspaceFolder:" + renamed.name + "}/src")
        self.assertNotIn("${workspaceFolder:" + self.data.name + "}", json.dumps(settings))
        self.assertEqual(workspace["folders"][2], {"name": "Other tools", "path": "../../other"})
        self.assertFalse((renamed_data / self.launcher.name).exists())
        new_launcher = renamed_data / project_vscode.launcher_name(renamed)
        self.assertEqual(new_launcher.read_bytes(), launcher_bytes)
        before = (renamed_data / project_vscode.WORKSPACE).read_bytes()
        project_vscode.rewrite(renamed_data, self.code, renamed, self.data.name)
        self.assertEqual((renamed_data / project_vscode.WORKSPACE).read_bytes(), before)
        self.assertEqual(project_vscode.write(renamed_data, renamed, self.tool), [])

    def test_rename_does_not_overwrite_an_existing_destination_launcher(self):
        self.write()
        renamed = self.code.with_name("Renamed")
        destination = self.data / project_vscode.launcher_name(renamed)
        destination.write_bytes(b"owner file\n")
        before = self.workspace.read_bytes()
        with self.assertRaises(FileExistsError):
            project_vscode.rewrite(self.data, self.code, renamed, self.data.name)
        self.assertEqual(destination.read_bytes(), b"owner file\n")
        self.assertEqual(self.workspace.read_bytes(), before)
        self.assertTrue(self.launcher.exists())


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": ["kaizen_components.project_vscode"],
}
