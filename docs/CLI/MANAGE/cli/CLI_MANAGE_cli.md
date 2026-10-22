# kaizen.py manage cli

Manage the command interface and its generated command documentation.

Open a verb page for its complete command reference.

| Verb | Purpose | Open |
| --- | --- | --- |
| `help` | Prints every CLI help page in hierarchy order: the root, the families, the areas and the verbs. Use when the whole command surface must be read at once, such as to search it in a terminal. | [CLI_MANAGE_cli_help.md](CLI_MANAGE_cli_help.md) |
| `commands` | Regenerates or checks the active language's generated command reference against the command declarations: docs/CLI/ for English and docs/CLI/languages/<language>/ for other languages. Use after a command, its arguments or its help text change, or to confirm the pages are current. | [CLI_MANAGE_cli_commands.md](CLI_MANAGE_cli_commands.md) |
