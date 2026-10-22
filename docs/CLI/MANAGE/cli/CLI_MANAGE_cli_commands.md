# kaizen.py manage cli commands

[Area index and available verbs](CLI_MANAGE_cli.md).

Regenerates or checks the active language's generated command reference against the command declarations: docs/CLI/ for English and docs/CLI/languages/<language>/ for other languages. Use after a command, its arguments or its help text change, or to confirm the pages are current.

The reference holds the root, the family pages, and area folders containing an area index and one complete page per verb. Regenerate removes stray files only from the selected tree, preserving other language trees and their empty folders. Unsafe paths and filename collisions are refused before any write.

Select one action: --regenerate or --check. No action displays this help. The two actions cannot be combined.

Usage: `kaizen.py manage cli commands [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--regenerate` | flag | write the active language's pages and remove its stray files: docs/CLI/ for English, docs/CLI/languages/<language>/ otherwise; preserve other language trees |
| `--check` | flag | check the active language's pages against the declarations: docs/CLI/ for English, docs/CLI/languages/<language>/ otherwise; write nothing |
| `--language` | flag | language package for these generated CLI pages, such as english or spanish; omitted uses cli.language_pack; does not change configuration |

Example: `kaizen.py manage cli commands --check --output_json`
