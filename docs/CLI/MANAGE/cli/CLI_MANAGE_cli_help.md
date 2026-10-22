# kaizen.py manage cli help

[Area index and available verbs](CLI_MANAGE_cli.md).

Prints every CLI help page in hierarchy order: the root, the families, the areas and the verbs. Use when the whole command surface must be read at once, such as to search it in a terminal.

Usage: `kaizen.py manage cli help [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |

Example: `kaizen.py manage cli help --output_json`
