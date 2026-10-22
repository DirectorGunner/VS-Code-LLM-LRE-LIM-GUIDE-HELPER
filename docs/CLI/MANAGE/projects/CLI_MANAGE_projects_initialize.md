# kaizen.py manage projects initialize

[Area index and available verbs](CLI_MANAGE_projects.md).

Run from inside a project folder in DEVROOT: makes or repairs the project's Kaizen folder in DEVROOT/PROJECTS with its folders, basic Claude Code and Codex settings, a VS Code workspace and Windows launcher, seeded documents and a new control database, registers it, and binds a replaced project folder to the existing Kaizen folder. Use when starting Kaizen on a project, after its Kaizen folder lost parts, or when a command is refused because the project folder was replaced.

The Kaizen folder holds db, work, docs, generation, user, runtime, lint and graph. Run again, it creates only what is missing; after a mismatch refusal, it binds this folder to the existing Kaizen folder. Nothing is written in the project folder.

The Kaizen folder also holds _workspace/project.code-workspace and open_<project folder name>_vscode.cmd. The workspace shows the Kaizen data folder and the source folder, with terminals starting in the Kaizen folder. New workspaces inherit terminal profiles, Python configuration and editor settings from the tool's _workspace/agent-kaizen-tools.code-workspace when present, with paths adapted for the project. Developer PowerShell starts in the project data folder while using the shared tool installation and Python environment. On Windows, open the launcher to start VS Code with both folders. Initialization preserves existing workspace and launcher customizations and creates either file when missing. A project rename updates folder references throughout the workspace settings and the launcher name.

Usage: `kaizen.py manage projects initialize [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |

Example: `kaizen.py manage projects initialize --output_json`
