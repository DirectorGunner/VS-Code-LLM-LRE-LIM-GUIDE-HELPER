"""Seed a project's VS Code workspace and Windows launcher inside its Kaizen data folder.

The workspace inherits the tool workspace's editor and terminal settings, rebases its folder variables and starts
terminals in the data folder, where agent settings live. Its Python and tool paths still refer to the shared install.
Initialization creates missing files only. Project renames update the owned folder references and launcher name,
preserving other workspace settings. The launcher locates VS Code without changing PATH or starting it during setup.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from kaizen_components.json_text import json_text
from kaizen_components.project_hosts import _replace

WORKSPACE = Path("_workspace") / "project.code-workspace"
TOOL_WORKSPACE = Path("_workspace") / "agent-kaizen-tools.code-workspace"
LAUNCHER = (
    "@echo off\n"
    "setlocal EnableExtensions DisableDelayedExpansion\n"
    'set "WS=%~dp0_workspace\\project.code-workspace"\n'
    'cd /d "%~dp0"\n'
    'set "VSCODE_EXE="\n'
    'for /f "delims=" %%I in (\'where code.cmd 2^>nul\') do if exist "%%~dpI..\\Code.exe" '
    'set "VSCODE_EXE=%%~dpI..\\Code.exe"\n'
    "if defined VSCODE_EXE (\n"
    '  start "" "%VSCODE_EXE%" "%WS%"\n'
    ") else (\n"
    '  start "" "%WS%"\n'
    ")\n"
    "endlocal\n"
).replace("\n", "\r\n")


def launcher_name(code_folder: Path) -> str:
    """The owner-requested Windows launcher name, using the source folder's spelling."""

    return f"open_{code_folder.name}_vscode.cmd"


def _relative(folder: Path, workspace_folder: Path) -> str:
    """Workspace folder paths remain relative when the DEVROOT tree moves."""

    return Path(os.path.relpath(folder, workspace_folder)).as_posix()


def _substitute(value: Any, replacements: dict[str, str]) -> Any:
    """Rebase workspace variables throughout settings without changing other values or keys."""

    if isinstance(value, str):
        for old, new in replacements.items():
            value = value.replace(old, new)
        return value
    if isinstance(value, list):
        return [_substitute(item, replacements) for item in value]
    if isinstance(value, dict):
        return {key: _substitute(item, replacements) for key, item in value.items()}
    return value


def workspace_settings(data_root: Path, code_folder: Path, tool_root: Path) -> dict[str, Any]:
    """Inherit installed settings while keeping shared tools and project terminal startup distinct."""

    data_ref = "${workspaceFolder:" + data_root.name + "}"
    venv = data_ref + "/" + _relative(code_folder.parent / "Python" / "venvs" / "kaizen", data_root)
    settings: dict[str, Any] = {
        "terminal.integrated.cwd": data_ref,
        "python.defaultInterpreterPath": venv + ("/Scripts/python.exe" if os.name == "nt" else "/bin/python"),
        "files.exclude": {"**/__pycache__": True}, "search.exclude": {"**/__pycache__": True},
    }
    source = tool_root / TOOL_WORKSPACE
    if not source.is_file():
        return settings
    template = json.loads(source.read_text(encoding="utf-8-sig"))
    replacements = {}
    for index, folder in enumerate(template.get("folders", [])):
        if "path" not in folder:
            continue
        root = (source.parent / folder["path"]).resolve()
        name = folder.get("name", root.name)
        reference = data_ref + "/" + _relative(root, data_root)
        replacements["${workspaceFolder:" + name + "}"] = reference
        if index == 0:
            replacements["${workspaceFolder}"] = reference
    original = template.get("settings", {})
    settings.update(_substitute(original, replacements))
    settings["terminal.integrated.cwd"] = data_ref
    profile_name = original.get("terminal.integrated.defaultProfile.windows")
    profile = original.get("terminal.integrated.profiles.windows", {}).get(profile_name, {})
    args = profile.get("args", [])
    if isinstance(args, list) and len(args) >= 2 and args[-2].lower() == "-command":
        command = args[-1]
        environment = original.get("terminal.integrated.env.windows", {})
        tool = environment.get("AGENT_KAIZEN_ROOT")
        python = environment.get("AGENT_KAIZEN_VENV")
        # Environment values keep folder apostrophes and other shell syntax out of executable PowerShell text.
        if tool:
            command = command.replace("'" + tool + "'", "$env:AGENT_KAIZEN_ROOT")
        if python:
            command = command.replace("'" + python + "/Scripts/Activate.ps1'",
                                      "(Join-Path $env:AGENT_KAIZEN_VENV 'Scripts/Activate.ps1')")
        command = _substitute(command, replacements)
        command += ("; $projectRoot=(Resolve-Path -LiteralPath $env:KAIZEN_PROJECT_ROOT).Path; "
                    "Set-Location -LiteralPath $projectRoot")
        settings["terminal.integrated.profiles.windows"][profile_name]["args"][-1] = command
        settings.setdefault("terminal.integrated.env.windows", {})["KAIZEN_PROJECT_ROOT"] = data_ref
    return settings


def write(data_root: Path, code_folder: Path, tool_root: Path | None = None) -> list[Path]:
    """Create missing editor artifacts without replacing owner customizations."""

    workspace_path = data_root / WORKSPACE
    created = []
    if not workspace_path.exists():
        workspace = {
            "folders": [{"name": data_root.name, "path": _relative(data_root, workspace_path.parent)},
                        {"name": code_folder.name, "path": _relative(code_folder, workspace_path.parent)}],
            "settings": workspace_settings(data_root, code_folder, tool_root or Path(os.environ["KAIZEN"])),
        }
        _replace(workspace_path, json_text(workspace, indent=2) + "\n")
        created.append(workspace_path)
    launcher = data_root / launcher_name(code_folder)
    if not launcher.exists():
        _replace(launcher, LAUNCHER)
        created.append(launcher)
    return created


def rewrite(data_root: Path, old_folder: Path, new_folder: Path, old_data_name: str) -> None:
    """Follow the existing project rename, preserving unrelated workspace entries and settings."""

    old_launcher, new_launcher = data_root / launcher_name(old_folder), data_root / launcher_name(new_folder)
    if old_launcher != new_launcher and old_launcher.exists() and new_launcher.exists():
        raise FileExistsError(new_launcher)
    path = data_root / WORKSPACE
    if path.is_file():
        workspace = json.loads(path.read_text(encoding="utf-8"))
        changed = False
        replacements = {}
        for folder in workspace.get("folders", []):
            if "path" not in folder:
                continue
            resolved = (path.parent / folder["path"]).resolve()
            if resolved == old_folder.resolve():
                folder["path"] = _relative(new_folder, path.parent)
                if folder.get("name") == old_folder.name:
                    folder["name"] = new_folder.name
                    replacements["${workspaceFolder:" + old_folder.name + "}"] = (
                        "${workspaceFolder:" + new_folder.name + "}")
                changed = True
            elif resolved == data_root.resolve() and folder.get("name") == old_data_name:
                folder["name"] = data_root.name
                replacements["${workspaceFolder:" + old_data_name + "}"] = (
                    "${workspaceFolder:" + data_root.name + "}")
                changed = True
        settings = workspace.get("settings", {})
        updated = _substitute(settings, replacements)
        if updated != settings:
            workspace["settings"] = updated
            changed = True
        if changed:
            _replace(path, json_text(workspace, indent=2) + "\n")
    if old_launcher != new_launcher and old_launcher.is_file():
        old_launcher.rename(new_launcher)
