# kaizen.py scope plan rehash

[Area index and available verbs](CLI_SCOPE_plan.md).

Restamps a plan's stored revision digests from its stored content, and those of every program pinning a restamped revision; approvals anchored at a restamped digest go stale. Use when a plan's content_hash_verified reads false while its content is right.

Usage: `kaizen.py scope plan rehash [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--id` | flag | ID of the record to read or change |

Example: `kaizen.py scope plan rehash --id p_... --output_json`
