# kaizen.py manage projects

Each project's Kaizen folder in DEVROOT/PROJECTS: initialize makes it from inside the project folder, repairs missing folders and files when run again, and binds a replaced project folder to the existing Kaizen folder.

Open a verb page for its complete command reference.

| Verb | Purpose | Open |
| --- | --- | --- |
| `initialize` | Run from inside a project folder in DEVROOT: makes or repairs the project's Kaizen folder in DEVROOT/PROJECTS with its folders, basic Claude Code and Codex settings, a VS Code workspace and Windows launcher, seeded documents and a new control database, registers it, and binds a replaced project folder to the existing Kaizen folder. Use when starting Kaizen on a project, after its Kaizen folder lost parts, or when a command is refused because the project folder was replaced. | [CLI_MANAGE_projects_initialize.md](CLI_MANAGE_projects_initialize.md) |
