# kaizen.py scope program rehash

[Area index and available verbs](CLI_SCOPE_program.md).

Restamps a program's stored revision digests and member manifest digests from its stored content; approvals anchored at a restamped digest go stale. Use when a program's content_hash_verified reads false while its content is right.

Usage: `kaizen.py scope program rehash [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--id` | flag | ID of the record to read or change |

Example: `kaizen.py scope program rehash --id prg_... --output_json`
