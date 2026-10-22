# kaizen.py scope task rehash

[Area index and available verbs](CLI_SCOPE_task.md).

Restamps a task's stored revision digests from its stored content; no plan or program changes. Use when a task's content_hash_verified reads false while its content is right.

Usage: `kaizen.py scope task rehash [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--id` | flag | ID of the record to read or change |

Example: `kaizen.py scope task rehash --id t_... --output_json`
