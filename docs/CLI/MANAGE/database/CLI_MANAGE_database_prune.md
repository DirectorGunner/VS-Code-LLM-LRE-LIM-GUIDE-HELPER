# kaizen.py manage database prune

[Area index and available verbs](CLI_MANAGE_database.md).

Removes recorded work allocations whose folders hold no file, deleting each row and its empty folder; folders holding any file and folders no allocation records stay. Use when `manage harness status` counts unbound work allocations that were never used.

Select one action: --abandoned_work. No action displays this help.

Usage: `kaizen.py manage database prune [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--abandoned_work` | flag | remove every unbound work allocation whose folder holds no file, with its row |

Example: `kaizen.py manage database prune --output_json`
